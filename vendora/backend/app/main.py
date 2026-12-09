"""Vendora API — FastAPI application factory.

Runtime layers, outermost first:
    CORS → request context (JSON logs + X-Request-ID) → rate limit → routes

Every error leaves the process as the contract envelope
`{"detail": str, "code": str, "fields": {...} | null}`.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.db import dispose_engine
from app.middleware.body_limit import BodyLimitMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_context import RequestContextMiddleware
from app.middleware.security import build_cors_kwargs, security_headers
from app.services.errors import VendoraHTTPError

logging.basicConfig(
    level=logging.INFO if not settings.is_production else logging.WARNING,
    format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}',
)
logger = logging.getLogger("vendora")

API = settings.api_v1_prefix

_DEFAULT_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    500: "INTERNAL_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


def _envelope(
    status_code: int,
    detail: str,
    code: str | None = None,
    fields: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": detail,
            "code": code or _DEFAULT_CODES.get(status_code, "ERROR"),
            "fields": fields,
        },
        headers=headers,
    )


def _install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(VendoraHTTPError)
    async def vendora_error(_: Request, exc: VendoraHTTPError) -> JSONResponse:
        return _envelope(exc.status_code, exc.detail, exc.code, exc.fields, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields: dict[str, str] = {}
        for error in exc.errors():
            location = ".".join(
                str(part) for part in error.get("loc", ()) if part not in {"body", "query", "path"}
            )
            fields.setdefault(location or "body", error.get("msg", "Invalid value"))
        first = next(iter(fields.values()), "Request validation failed")
        return _envelope(422, f"Request validation failed: {first}", "VALIDATION_ERROR", fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        headers = dict(exc.headers) if exc.headers else None
        return _envelope(exc.status_code, detail, _DEFAULT_CODES.get(exc.status_code), None, headers)

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
        logger.warning("integrity_error path=%s error=%s", request.url.path, exc.__class__.__name__)
        return _envelope(409, "This change conflicts with an existing record", "CONFLICT")

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.exception("database_error path=%s", request.url.path)
        return _envelope(500, "A database error occurred. Please retry.", "DATABASE_ERROR")

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error path=%s", request.url.path)
        return _envelope(500, "An unexpected error occurred. Please retry.", "INTERNAL_ERROR")


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201, ARG001
    problems = settings.assert_production_safe()
    if problems:
        for problem in problems:
            logger.error("production_config_error: %s", problem)
        raise RuntimeError(
            "Refusing to start in production with unsafe configuration: " + "; ".join(problems)
        )
    if not settings.is_production:
        logger.info(
            "vendora_start env=%s mock_ai=%s mock_external=%s storage=%s",
            settings.env,
            settings.mock_ai,
            settings.mock_external,
            settings.storage_backend,
        )
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    # Interactive docs and the OpenAPI schema are development conveniences:
    # they are hidden in production so the API surface is not advertised.
    # The kwargs must be passed explicitly (None disables) — omitting them
    # would fall back to FastAPI's defaults.
    docs_kwargs = (
        {"docs_url": None, "redoc_url": None, "openapi_url": None}
        if settings.is_production
        else {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}
    )
    app = FastAPI(
        title=settings.api_title,
        version=settings.api_version,
        description=(
            "Vendora — autonomous B2B procurement and RFQ agent. "
            "Multi-tenant organizations, AI quote parsing, landed-cost comparison, "
            "negotiation drafting and GST-compliant purchase orders."
        ),
        lifespan=lifespan,
        contact={"name": "Vendora", "url": "https://github.com/farhanakhtar001458-ai/Vendora-ai"},
        license_info={"name": "MIT"},
        **docs_kwargs,
    )

    _install_error_handlers(app)

    if settings.is_production and len(settings.cors_origin_list) != 1:
        raise RuntimeError(
            "CORS_ORIGINS must list exactly one origin in production (the web app), got "
            f"{settings.cors_origin_list}"
        )

    # Innermost first: body limit sits below the rate limiter so rejected
    # oversized requests still count against the attacker's budget.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(CORSMiddleware, **build_cors_kwargs())

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):  # noqa: ANN001, ANN202
        response = await call_next(request)
        for header, value in security_headers().items():
            response.headers.setdefault(header, value)
        return response

    def include(module_path: str, attribute: str = "router", *, prefix: str = "", tags: Any = None) -> bool:
        """Mount a router if its module exists (keeps partial builds bootable)."""
        try:
            module = __import__(module_path, fromlist=[attribute])
            router = getattr(module, attribute)
        except (ImportError, AttributeError):
            logger.warning("router_missing module=%s attr=%s", module_path, attribute)
            return False
        app.include_router(router, prefix=prefix, tags=tags)
        return True

    # --- always-on: health, meta, auth/team, audit -------------------------
    include("app.api.health")

    api_routers: list[tuple[str, str, str]] = [
        ("app.api.auth", "router", f"{API}"),
        ("app.api.auth", "org_router", f"{API}"),
        ("app.api.audit", "router", f"{API}"),
        ("app.api.assistant", "router", f"{API}"),
        ("app.api.calls", "router", f"{API}"),
        ("app.api.vendors", "router", f"{API}"),
        ("app.api.rfqs", "router", f"{API}"),
        ("app.api.quotes", "router", f"{API}"),
        ("app.api.negotiations", "router", f"{API}"),
        ("app.api.purchase_orders", "router", f"{API}"),
        ("app.api.dashboard", "router", f"{API}"),
    ]
    for module_path, attribute, prefix in api_routers:
        include(module_path, attribute, prefix=prefix)

    # --- feature modules ------------------------------------------------
    include("app.storage.downlink", "router", prefix=API)
    include("app.integrations.webhook_router", "router")

    if not settings.is_production:
        include("app.api.dev_simulator", "router", prefix=API)
    else:
        logger.info("dev_simulator disabled (ENV=production)")

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, Any]:
        response: dict[str, Any] = {
            "name": settings.app_name,
            "version": settings.api_version,
            "health": "/health",
            "api": API,
        }
        if not settings.is_production:
            response["docs"] = "/docs"
        return response

    logger.info("vendora_routes=%d", len(app.routes))
    return app


app = create_app()

__all__ = ["app", "create_app"]
