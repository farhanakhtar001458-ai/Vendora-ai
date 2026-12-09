"""Provider-agnostic async LLM client with mock mode and schema enforcement.

* Providers: Google Gemini (`generateContent`) and OpenAI (`/v1/chat/completions`).
* `MOCK_AI=true` (the local default) or a missing API key short-circuits to a
  deterministic mock payload with **zero network calls**.
* Retries: exponential backoff with jitter, only for 429 / 5xx / timeouts.
* Output: strict JSON. `extract_json` tolerates fenced blocks and leading prose.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import random
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger("vendora.ai")

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
OPENAI_BASE = "https://api.openai.com/v1"

_JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """Raised when the model cannot produce a usable structured response."""

    def __init__(self, message: str, *, status_code: int | None = None, retryable: bool = False) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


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
    if provider() == "openai":
        return settings.ai_model or "gpt-4o-mini"
    return settings.ai_model or "gemini-2.0-flash"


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
    client: httpx.AsyncClient, *, system_prompt: str, user_prompt: str, images: list[tuple[bytes, str]] | None
) -> str:
    url = f"{GEMINI_BASE}/{model_name()}:generateContent"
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
        )
    if response.status_code >= 400:
        raise LLMError(
            f"Gemini error {response.status_code}: {response.text[:300]}", status_code=response.status_code
        )
    data = response.json()
    try:
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(part.get("text", "") for part in parts)
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("Gemini returned an unexpected payload") from exc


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
        )
    if response.status_code >= 400:
        raise LLMError(
            f"OpenAI error {response.status_code}: {response.text[:300]}", status_code=response.status_code
        )
    data = response.json()
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("OpenAI returned an unexpected payload") from exc


async def complete_json(
    *,
    system_prompt: str,
    user_prompt: str,
    images: list[tuple[bytes, str]] | None = None,
    schema_hint: str | None = None,
    mock_payload: dict[str, Any] | None = None,
) -> LLMResult:
    """Return a JSON object from the configured model.

    `mock_payload` is returned verbatim in mock mode so callers can stay
    deterministic (this is what the dev simulator and tests exercise).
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

    attempts = max(1, int(settings.ai_max_retries))
    timeout = httpx.Timeout(settings.ai_timeout_seconds, connect=10.0)
    last_error: LLMError | None = None

    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(1, attempts + 1):
            try:
                if provider() == "openai":
                    text = await _call_openai(
                        client, system_prompt=system, user_prompt=user_prompt, images=images
                    )
                else:
                    text = await _call_gemini(
                        client, system_prompt=system, user_prompt=user_prompt, images=images
                    )
                payload = extract_json(text)
                return LLMResult(
                    text=text,
                    model=model_name(),
                    used_mock=False,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    payload=payload,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = LLMError(f"Model request failed: {exc}", retryable=True)
            except LLMError as exc:
                last_error = exc
                if not exc.retryable:
                    raise
            if attempt < attempts:
                backoff = min(2**attempt * 0.5, 8.0) + random.uniform(0, 0.35)
                logger.warning(
                    "llm_retry attempt=%s/%s provider=%s wait=%.2fs",
                    attempt,
                    attempts,
                    provider(),
                    backoff,
                )
                await asyncio.sleep(backoff)

    raise LLMError(f"Model failed after {attempts} attempts: {last_error}")


async def health_check() -> dict[str, Any]:
    """Lightweight provider status for `/api/v1/meta` style bootstrapping."""
    return {
        "provider": provider(),
        "model": model_name(),
        "mock": is_mock_mode(),
        "configured": bool(settings.gemini_api_key if provider() == "gemini" else settings.openai_api_key),
    }


async def stream_text(
    *,
    system_prompt: str,
    user_prompt: str,
    mock_response: str | None = None,
) -> AsyncIterator[str]:
    """Stream plain-text completions from the configured model.

    Used by the AI assistant chat endpoint. Gemini streams via
    `streamGenerateContent?alt=sse`; in mock mode the (deterministic)
    `mock_response` is chunked so the UI can exercise the full streaming
    animation with zero network calls.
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

    timeout = httpx.Timeout(settings.ai_timeout_seconds, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider() == "openai":
            payload = _openai_payload(system_prompt=system_prompt, user_prompt=user_prompt, images=None)
            async with client.stream(
                "POST", f"{OPENAI_BASE}/chat/completions", json=payload
            ) as response:
                if response.status_code >= 400:
                    body = await response.aread()
                    raise LLMError(f"OpenAI error {response.status_code}: {body[:300]!r}")
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    data = line[len("data: "):]
                    if data == "[DONE]":
                        return
                    try:
                        chunk = json.loads(data)
                        delta = chunk["choices"][0].get("delta", {}).get("content") or ""
                    except (KeyError, IndexError, TypeError, ValueError):
                        continue
                    if delta:
                        yield delta
            return

        payload = _gemini_payload(system_prompt=system_prompt, user_prompt=user_prompt, images=None)
        payload.pop("generationConfig", None)
        async with client.stream(
            "POST",
            f"{GEMINI_BASE}/{model_name()}:streamGenerateContent",
            params={"key": settings.gemini_api_key, "alt": "sse"},
            json=payload,
        ) as response:
            if response.status_code >= 400:
                body = await response.aread()
                raise LLMError(f"Gemini error {response.status_code}: {body[:300]!r}")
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
