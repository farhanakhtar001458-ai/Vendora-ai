"""Structured JSON access logging with request correlation ids."""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import UTC, datetime

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("vendora.request")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False

_SKIP_PATHS = {"/health", "/ready", "/favicon.ico"}


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Emit one JSON log line per request and set `X-Request-ID`."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        started = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            self._log(request, request_id, 500, duration_ms)
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        if request.url.path not in _SKIP_PATHS:
            self._log(request, request_id, response.status_code, duration_ms)
        return response

    @staticmethod
    def _log(request: Request, request_id: str, status_code: int, duration_ms: float) -> None:
        state = request.state
        forwarded = request.headers.get("x-forwarded-for")
        client_ip = (
            forwarded.split(",")[0].strip()
            if forwarded
            else (request.client.host if request.client else None)
        )
        logger.info(
            json.dumps(
                {
                    "ts": datetime.now(UTC).isoformat(),
                    "level": "info",
                    "event": "http_request",
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "query": request.url.query or None,
                    "status": status_code,
                    "duration_ms": duration_ms,
                    "org_id": getattr(state, "org_id", None),
                    "user_id": getattr(state, "user_id", None),
                    "ip": client_ip,
                },
                default=str,
            )
        )


__all__ = ["RequestContextMiddleware"]
