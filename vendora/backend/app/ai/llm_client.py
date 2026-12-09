"""Provider-agnostic async LLM client with mock mode and schema enforcement.

* Providers: Google Gemini (`generateContent`) and OpenAI (`/v1/chat/completions`).
* **Automatic model failover**: every request walks the ordered Gemini
  model chain (primary → fallbacks) from `app.ai.model_failover`. A model
  that returns 429/5xx, times out, fails at the transport level, or
  produces no usable response is marked unavailable (circuit breaker) and
  the next model serves the request — automatically, with no user retry.
* `MOCK_AI=true` (the local default) or a missing API key short-circuits to a
  deterministic mock payload with **zero network calls** — this is a dev/test
  convenience only and never runs in production (config refuses mock mode
  in prod).
* Output: strict JSON. `extract_json` tolerates fenced blocks and leading prose.

API keys never reach logs or client-visible errors: log records carry model
names and status codes only, and user-facing errors are sanitized summaries.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import random
import re
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.ai import model_failover
from app.config import settings

logger = logging.getLogger("vendora.ai")

def _gemini_base() -> str:
    return (settings.gemini_base_url or "https://generativelanguage.googleapis.com/v1beta/models").rstrip("/")
OPENAI_BASE = "https://api.openai.com/v1"

_JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """Raised when the model chain cannot produce a usable response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
        model: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.model = model


@dataclass(slots=True)
class LLMResult:
    text: str
    model: str
    used_mock: bool
    latency_ms: int
    payload: dict[str, Any] | None = field(default=None)


def is_mock_mode() -> bool:
    """True when the deterministic offline model should be used."""
    return settings.mock_ai


def provider() -> str:
    return (settings.ai_provider or "gemini").strip().lower()


def model_name() -> str:
    """Primary model of the chain (used for display/health endpoints)."""
    if provider() == "openai":
        return settings.ai_model or "gpt-4o-mini"
    return model_failover.primary_model()


def extract_json(text: str) -> dict[str, Any]:
    """Parse a JSON object out of a model response (fences / prose tolerated)."""
    if not text:
        raise LLMError("Empty model response")
    candidates: list[str] = []
    fenced = _JSON_FENCE.search(text)
    if fenced:
        candidates.append(fenced.group(1))
    candidates.append(text)

    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(candidate[start : end + 1])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    raise LLMError("Model response did not contain a JSON object")


def _decode_image(image: tuple[bytes, str]) -> tuple[str, str]:
    data, mime = image
    return base64.b64encode(data).decode("ascii"), mime or "image/png"


def _gemini_payload(
    *, system_prompt: str, user_prompt: str, images: list[tuple[bytes, str]] | None
) -> dict[str, Any]:
    parts: list[dict[str, Any]] = [{"text": user_prompt}]
    for image in images or []:
        encoded, mime = _decode_image(image)
        parts.append({"inline_data": {"mime_type": mime, "data": encoded}})
    return {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.1,
            "topP": 0.9,
            "maxOutputTokens": 2048,
            "responseMimeType": "application/json",
        },
    }


def _openai_payload(
    *, system_prompt: str, user_prompt: str, images: list[tuple[bytes, str]] | None
) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
    for image in images or []:
        encoded, mime = _decode_image(image)
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
    return {
        "model": model_name(),
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content if images else user_prompt},
        ],
    }


async def _call_gemini(
    client: httpx.AsyncClient,
    *,
    model: str,
    system_prompt: str,
    user_prompt: str,
    images: list[tuple[bytes, str]] | None,
) -> str:
    url = f"{_gemini_base()}/{model}:generateContent"
    response = await client.post(
        url,
        params={"key": settings.gemini_api_key},
        json=_gemini_payload(system_prompt=system_prompt, user_prompt=user_prompt, images=images),
    )
    if response.status_code in _RETRYABLE_STATUS:
        raise LLMError(
            f"Gemini transient error {response.status_code}",
            status_code=response.status_code,
            retryable=True,
            model=model,
        )
    if response.status_code >= 400:
        raise LLMError(
            f"Gemini error {response.status_code}",
            status_code=response.status_code,
            retryable=False,
            model=model,
        )
    data = response.json()
    try:
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(part.get("text", "") for part in parts)
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError(
            "Gemini returned an unexpected payload",
            retryable=True,
            model=model,
        ) from exc


async def _call_openai(
    client: httpx.AsyncClient, *, system_prompt: str, user_prompt: str, images: list[tuple[bytes, str]] | None
) -> str:
    response = await client.post(
        f"{OPENAI_BASE}/chat/completions",
        headers={"Authorization": f"Bearer {settings.openai_api_key}"},
        json=_openai_payload(system_prompt=system_prompt, user_prompt=user_prompt, images=images),
    )
    if response.status_code in _RETRYABLE_STATUS:
        raise LLMError(
            f"OpenAI transient error {response.status_code}",
            status_code=response.status_code,
            retryable=True,
            model=model_name(),
        )
    if response.status_code >= 400:
        raise LLMError(f"OpenAI error {response.status_code}", status_code=response.status_code, model=model_name())
    data = response.json()
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("OpenAI returned an unexpected payload", retryable=True, model=model_name()) from exc


async def complete_json(
    *,
    system_prompt: str,
    user_prompt: str,
    images: list[tuple[bytes, str]] | None = None,
    schema_hint: str | None = None,
    mock_payload: dict[str, Any] | None = None,
) -> LLMResult:
    """Return a JSON object from the failover chain.

    Walks the model chain in order: the first model that succeeds serves the
    request; failing models are tripped open (circuit breaker) and skipped
    until their cooldown elapses. `mock_payload` is returned verbatim in
    mock mode so callers can stay deterministic (dev/test convenience only).
    """
    started = time.perf_counter()
    system = system_prompt
    if schema_hint:
        system = f"{system_prompt}\n\nRespond with JSON that matches this schema:\n{schema_hint}"

    if is_mock_mode():
        payload = dict(mock_payload or {"ok": True, "mock": True})
        return LLMResult(
            text=json.dumps(payload),
            model=f"mock:{provider()}",
            used_mock=True,
            latency_ms=int((time.perf_counter() - started) * 1000),
            payload=payload,
        )

    if provider() == "gemini" and not settings.gemini_api_key:
        raise LLMError("GEMINI_API_KEY is not configured; refusing to fall back to mock AI")
    if provider() == "openai" and not settings.openai_api_key:
        raise LLMError("OPENAI_API_KEY is not configured; refusing to fall back to mock AI")

    chain = model_failover.get_chain()
    timeout = httpx.Timeout(settings.ai_model_timeout_seconds, connect=10.0)
    attempted: list[str] = []
    failed: dict[str, int | None] = {}
    last_error: LLMError | None = None

    async with httpx.AsyncClient(timeout=timeout) as client:
        for model in chain.available_models():
            attempted.append(model.name)
            model_started = time.perf_counter()
            try:
                text = await _call_gemini(
                    client,
                    model=model.name,
                    system_prompt=system,
                    user_prompt=user_prompt,
                    images=images,
                )
                payload = extract_json(text)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                latency = int((time.perf_counter() - model_started) * 1000)
                last_error = LLMError(f"Model request failed: {type(exc).__name__}", retryable=True, model=model.name)
                failed[model.name] = None
                chain.mark_failure(model, status_code=None, error=str(last_error))
                logger.warning(
                    "ai_model_attempt model=%s event=timeout_or_transport latency_ms=%s",
                    model.name,
                    latency,
                )
                await _failover_backoff(len(attempted))
                continue
            except LLMError as exc:
                latency = int((time.perf_counter() - model_started) * 1000)
                last_error = exc
                failed[model.name] = exc.status_code
                chain.mark_failure(model, status_code=exc.status_code, error=str(exc))
                logger.warning(
                    "ai_model_attempt model=%s event=failed status_code=%s latency_ms=%s",
                    model.name,
                    exc.status_code,
                    latency,
                )
                if not exc.retryable:
                    # Non-transient failure (e.g. bad request): still give the
                    # next model a chance, but the breaker stays closed.
                    await _failover_backoff(len(attempted))
                continue

            latency_ms = int((time.perf_counter() - model_started) * 1000)
            chain.mark_success(model, latency_ms=latency_ms)
            model_failover.log_request(
                attempted=attempted, failed=failed, succeeded=model.name, total_latency_ms=int((time.perf_counter() - started) * 1000)
            )
            return LLMResult(
                text=text,
                model=model.name,
                used_mock=False,
                latency_ms=int((time.perf_counter() - started) * 1000),
                payload=payload,
            )

    model_failover.log_request(
        attempted=attempted, failed=failed, succeeded=None, total_latency_ms=int((time.perf_counter() - started) * 1000)
    )
    raise LLMError(
        "All AI models are temporarily unavailable — please try again in a moment.",
        status_code=last_error.status_code if last_error else None,
        retryable=True,
    )


async def _failover_backoff(attempt: int) -> None:
    """Short exponential backoff between chain steps for temporary errors."""
    backoff = min(2.0 ** min(attempt, 4) * 0.15, 1.0) + random.uniform(0, 0.1)
    await asyncio.sleep(backoff)


async def health_check() -> dict[str, Any]:
    """Lightweight provider + failover-chain status for monitoring endpoints."""
    chain = model_failover.get_chain()
    return {
        "provider": provider(),
        "model": model_name(),
        "mock": is_mock_mode(),
        "configured": bool(settings.gemini_api_key if provider() == "gemini" else settings.openai_api_key),
        "chain": [m.name for m in chain.models],
        "chain_status": chain.status(),
    }


async def stream_text(
    *,
    system_prompt: str,
    user_prompt: str,
    mock_response: str | None = None,
    on_model: Callable[[str], None] | None = None,
) -> AsyncIterator[str]:
    """Stream plain-text completions, failing over between models.

    Each chain step is a full `streamGenerateContent` attempt with the
    short per-model timeout. A model that errors **before** any token is
    emitted is tripped and the next model takes over automatically. If a
    stream breaks after tokens were already delivered, the request fails
    with a sanitized error (a partial-then-restarted stream would corrupt
    the conversation for the client).

    In mock mode the (deterministic) `mock_response` is chunked so the UI
    can exercise the full streaming animation with zero network calls.
    """
    if is_mock_mode():
        text = mock_response or "I'm running in mock mode right now — connect a real AI provider to enable live responses."
        for i in range(0, len(text), 24):
            yield text[i : i + 24]
            await asyncio.sleep(0.02)
        return

    if provider() == "gemini" and not settings.gemini_api_key:
        raise LLMError("GEMINI_API_KEY is not configured; refusing to fall back to mock AI")
    if provider() == "openai" and not settings.openai_api_key:
        raise LLMError("OPENAI_API_KEY is not configured; refusing to fall back to mock AI")

    chain = model_failover.get_chain()
    timeout = httpx.Timeout(settings.ai_model_timeout_seconds, connect=10.0)
    attempted: list[str] = []
    failed: dict[str, int | None] = {}
    overall_started = time.perf_counter()
    served = False  # True once any token has been delivered for this request

    async with httpx.AsyncClient(timeout=timeout) as client:
        for model in chain.available_models():
            attempted.append(model.name)
            model_started = time.perf_counter()
            notified = False
            try:
                async for delta in _stream_one(
                    client,
                    model=model.name,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                ):
                    if on_model is not None and not notified:
                        on_model(model.name)
                        notified = True
                    served = True
                    yield delta
            except (httpx.TimeoutException, httpx.TransportError, LLMError) as exc:
                status_code = getattr(exc, "status_code", None)
                if served:
                    # Tokens were already delivered to the client — restarting
                    # on another model would corrupt the conversation.
                    model_failover.log_request(
                        attempted=attempted,
                        failed=failed,
                        succeeded=None,
                        total_latency_ms=int((time.perf_counter() - overall_started) * 1000),
                    )
                    raise LLMError(
                        "The AI response was interrupted — please send your message again.",
                        retryable=True,
                    ) from None
                failed[model.name] = status_code
                chain.mark_failure(
                    model,
                    status_code=status_code,
                    error=getattr(exc, "message", type(exc).__name__),
                )
                logger.warning(
                    "ai_model_stream_attempt model=%s event=failed status_code=%s latency_ms=%s",
                    model.name,
                    status_code,
                    int((time.perf_counter() - model_started) * 1000),
                )
                if isinstance(exc, LLMError) and not exc.retryable:
                    # Hard client error (not transient): fail fast — no other
                    # model in the chain will help with the same request.
                    model_failover.log_request(
                        attempted=attempted,
                        failed=failed,
                        succeeded=None,
                        total_latency_ms=int((time.perf_counter() - overall_started) * 1000),
                    )
                    raise LLMError(
                        "The AI request could not be completed — please try again in a moment.",
                        status_code=exc.status_code,
                        retryable=False,
                    ) from None
                await _failover_backoff(len(attempted))
                continue

            latency_ms = int((time.perf_counter() - model_started) * 1000)
            chain.mark_success(model, latency_ms=latency_ms)
            model_failover.log_request(
                attempted=attempted,
                failed=failed,
                succeeded=model.name,
                total_latency_ms=int((time.perf_counter() - overall_started) * 1000),
            )
            return

    model_failover.log_request(
        attempted=attempted,
        failed=failed,
        succeeded=None,
        total_latency_ms=int((time.perf_counter() - overall_started) * 1000),
    )
    raise LLMError(
        "The AI service is temporarily unavailable — please try again in a moment.",
        retryable=True,
    )


async def _stream_one(
    client: httpx.AsyncClient, *, model: str, system_prompt: str, user_prompt: str
) -> AsyncIterator[str]:
    """Single streaming attempt against one model (Gemini SSE)."""
    payload = _gemini_payload(system_prompt=system_prompt, user_prompt=user_prompt, images=None)
    payload.pop("generationConfig", None)
    async with client.stream(
        "POST",
        f"{_gemini_base()}/{model}:streamGenerateContent",
        params={"key": settings.gemini_api_key, "alt": "sse"},
        json=payload,
    ) as response:
        if response.status_code >= 400:
            # Drain the body so the connection is released, but never log
            # or surface raw Gemini error text to users.
            await response.aread()
            raise LLMError(
                f"Gemini stream error {response.status_code}",
                status_code=response.status_code,
                retryable=response.status_code in _RETRYABLE_STATUS,
                model=model,
            )
        async for line in response.aiter_lines():
            if not line or not line.startswith("data: "):
                continue
            try:
                chunk = json.loads(line[len("data: "):])
            except ValueError:
                continue
            parts = (chunk.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
            text = "".join(part.get("text", "") for part in parts)
            if text:
                yield text


__all__ = [
    "LLMError",
    "LLMResult",
    "complete_json",
    "extract_json",
    "health_check",
    "is_mock_mode",
    "model_name",
    "provider",
    "stream_text",
]
