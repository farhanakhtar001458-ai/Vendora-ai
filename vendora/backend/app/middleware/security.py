"""CORS / security header configuration helpers."""

from __future__ import annotations

from typing import Any

from app.config import Settings, settings

# Dev-only preview hosts (E2B sandbox previews) are allowed in non-production.
_PREVIEW_PATTERN = r"https://[a-z0-9-]+-\d+\.e2b\.app"


def build_cors_kwargs(config: Settings | None = None) -> dict[str, Any]:
    """CORS kwargs for `FastAPI(CORSMiddleware, **build_cors_kwargs())`."""
    cfg = config or settings
    origins = list(cfg.cors_origin_list)
    kwargs: dict[str, Any] = {
        "allow_origins": origins,
        "allow_credentials": True,
        "allow_methods": ["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        "allow_headers": [
            "Authorization",
            "Content-Type",
            "Accept",
            "X-Request-ID",
            "X-Hub-Signature-256",
            "X-Vendora-Signature",
            "X-Inbound-Secret",
        ],
        "expose_headers": [
            "X-Request-ID",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "Content-Disposition",
            "Retry-After",
        ],
        "max_age": 600,
    }
    if not cfg.is_production:
        extra = [o for o in origins if o not in {f"https://{_PREVIEW_PATTERN}", _PREVIEW_PATTERN}]
        kwargs["allow_origins"] = extra
        kwargs["allow_origin_regex"] = (
            r"https?://(localhost|127\.0\.0\.1)(:\d+)?|" + _PREVIEW_PATTERN
        )
    return kwargs


def security_headers(is_production: bool | None = None) -> dict[str, str]:
    """Baseline hardening headers applied by `app.main`."""
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if (is_production if is_production is not None else settings.is_production):
        headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    return headers


__all__ = ["build_cors_kwargs", "security_headers"]
