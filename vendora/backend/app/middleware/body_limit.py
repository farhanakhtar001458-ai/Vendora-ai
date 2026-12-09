"""Request-body size limiting (DoS protection).

A pure-ASGI middleware that caps how many bytes a request may deliver:

* `MAX_BODY_MB` (default 1 MB) for everything else (JSON, form-encoded),
* `MAX_UPLOAD_MB + 1 MB` overhead for `multipart/form-data` uploads (the
  storage layer already enforces the per-file limit; this stops an attacker
  from flooding the server with a huge multipart body before the app reads it).

The check runs before any route handler:
1. a `Content-Length` header above the cap is rejected immediately (the common
   case — browsers, curl and API clients always send it),
2. the receive stream is counted as well, so chunked/streamed bodies that lie
   about their length are also caught mid-flight.

Rejections use the contract error envelope with `413 PAYLOAD_TOO_LARGE`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from starlette.responses import JSONResponse

from app.config import settings


class _BodyTooLarge(Exception):
    """Raised internally when the receive stream exceeds the configured cap."""


async def _disconnect_receive() -> dict:
    return {"type": "http.disconnect"}


class BodyLimitMiddleware:
    def __init__(
        self,
        app: Any,
        *,
        max_body_bytes: int | None = None,
        multipart_body_bytes: int | None = None,
    ) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes or settings.max_body_bytes
        self.multipart_body_bytes = multipart_body_bytes or settings.multipart_body_bytes

    async def __call__(
        self,
        scope: dict,
        receive: Callable[[], Awaitable[dict]],
        send: Callable[[dict], Awaitable[None]],
    ) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        headers = scope.get("headers", [])
        content_type = ""
        content_length: int | None = None
        for key, value in headers:
            if key == b"content-type":
                content_type = value.decode("latin-1")
            elif key == b"content-length":
                try:
                    content_length = int(value.decode("latin-1"))
                except (TypeError, ValueError):
                    content_length = None

        is_multipart = content_type.strip().lower().startswith("multipart/form-data")
        limit = self.multipart_body_bytes if is_multipart else self.max_body_bytes

        if content_length is not None and content_length > limit:
            await self._reject(scope, send, limit)
            return

        received = 0

        async def counting_receive() -> dict:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge
            return message

        try:
            await self.app(scope, counting_receive, send)
        except _BodyTooLarge:
            await self._reject(scope, send, limit)

    async def _reject(
        self,
        scope: dict,
        send: Callable[[dict], Awaitable[None]],
        limit: int,
    ) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "detail": f"Request body exceeds the {limit // (1024 * 1024)} MB limit",
                "code": "PAYLOAD_TOO_LARGE",
                "fields": None,
            },
        )
        await response(scope, _disconnect_receive, send)


__all__ = ["BodyLimitMiddleware"]
