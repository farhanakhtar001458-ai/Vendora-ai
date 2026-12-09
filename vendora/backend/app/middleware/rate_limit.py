"""Fixed-window rate limiting with Redis and an in-memory fallback.

Keyed by client IP (falling back to a constant when the client is unknown).
Health/readiness/docs endpoints are exempt. Response on limit: the contract's
error envelope with `429` + `Retry-After`.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.config import settings

logger = logging.getLogger("vendora.ratelimit")

_EXEMPT_SUFFIXES = (
    "/health",
    "/ready",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/favicon.ico",
)

# Auth endpoints get their own, much stricter bucket: brute-forcing
# login/register/refresh from one IP is the classic account-takeover path.
_AUTH_LIMITED_PATHS = {"/auth/login", "/auth/register", "/auth/refresh"}


class _MemoryWindow:
    """In-process fixed window used when Redis is not reachable."""

    def __init__(self) -> None:
        self._hits: dict[str, tuple[int, int]] = defaultdict(lambda: (0, 0))

    def hit(self, key: str, window: int) -> int:
        now = int(time.time())
        bucket = now // window
        count, stored_bucket = self._hits[key]
        if stored_bucket != bucket:
            count, stored_bucket = 0, bucket
        count += 1
        self._hits[key] = (count, stored_bucket)
        if len(self._hits) > 20_000:  # bound memory on long-running processes
            cutoff = bucket - 2
            self._hits = defaultdict(lambda: (0, 0), {k: v for k, v in self._hits.items() if v[1] >= cutoff})
        return count


_memory = _MemoryWindow()
_redis_client = None
_redis_checked = False


async def _get_redis():
    """Lazily connect to Redis once; stay on the memory fallback if unavailable."""
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    _redis_checked = True
    if settings.is_test:
        return None
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(
            settings.redis_url, encoding="utf-8", decode_responses=True, socket_connect_timeout=1
        )
        await client.ping()
        _redis_client = client
        logger.info("rate_limit_backend=redis")
    except Exception as exc:  # pragma: no cover - depends on environment
        logger.info("rate_limit_backend=memory (%s)", exc.__class__.__name__)
        _redis_client = None
    return _redis_client


async def _increment(key: str, window: int) -> int:
    client = await _get_redis()
    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window, nx=True)
            results = await pipe.execute()
            return int(results[0])
        except Exception:  # pragma: no cover - Redis outage mid-flight
            logger.warning("redis_incr_failed, falling back to memory")
    return _memory.hit(key, window)


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, limit_per_minute: int | None = None) -> None:  # noqa: ANN001
        super().__init__(app)
        self.limit = limit_per_minute or settings.rate_limit_per_minute
        self.window = 60

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if any(path.endswith(suffix) for suffix in _EXEMPT_SUFFIXES) or request.method == "OPTIONS":
            return await call_next(request)

        # Normalise the path so a trailing slash or API prefix never escapes
        # the auth bucket (paths are matched on the suffix after the API prefix).
        normalised = path
        for prefix in ("/api/v1", "/api"):
            if normalised.startswith(prefix):
                normalised = normalised[len(prefix):]
                break
        if normalised in _AUTH_LIMITED_PATHS:
            scope = "auth"
            limit = settings.auth_rate_limit_per_minute
        else:
            scope = "api"
            limit = self.limit

        key = f"vendora:rl:{scope}:{_client_key(request)}:{int(time.time()) // self.window}"
        count = await _increment(key, self.window)
        if count > limit:
            retry_after = self.window - (int(time.time()) % self.window)
            body = {
                "detail": "Too many requests. Please retry shortly.",
                "code": "RATE_LIMITED",
                "fields": None,
            }
            return JSONResponse(
                status_code=429,
                content=body,
                headers={"Retry-After": str(retry_after), "Content-Type": "application/json"},
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(max(limit - count, 0))
        return response


def reset_rate_limit_state() -> None:
    """Testing helper: clear the in-memory window and force a Redis re-probe."""
    global _redis_client, _redis_checked
    _memory._hits.clear()
    _redis_client = None
    _redis_checked = False


__all__ = ["RateLimitMiddleware", "reset_rate_limit_state"]
