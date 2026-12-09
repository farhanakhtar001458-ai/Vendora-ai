"""Tests for the automatic AI model failover system.

All scenarios run against the **real** request path (`complete_json` /
`stream_text`) with `httpx.MockTransport` simulating Gemini responses, so
failover behaviour is exercised end to end without network access:

1. Primary model works.
2. Primary returns 503 → fallback serves.
3. Primary returns 429 → fallback serves.
4. Primary times out → fallback serves.
5. First fallback fails too → second fallback succeeds.
6. Second fallback succeeds after two failures.

Plus: circuit-breaker cooldown + automatic recovery, sanitized user-facing
errors (no raw Gemini text), API keys never appear in errors/logs, and
mock mode stays untouched.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.ai import llm_client, model_failover

CHAIN = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def _gemini_body(text: str) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def _script_handler(responses: dict[str, object]):
    """Return a MockTransport handler keyed by model name in the URL."""

    def handler(request: httpx.Request) -> httpx.Response:
        model = request.url.path.split("/")[3].split(":")[0]
        outcome = responses.get(model, {"ok": _gemini_body("{}")})
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, httpx.Response):
            return outcome
        if isinstance(outcome, dict) and "ok" in outcome:
            return httpx.Response(200, json=outcome["ok"])
        if isinstance(outcome, tuple):  # (status, payload)
            status, payload = outcome
            return httpx.Response(status, json=payload)
        return httpx.Response(200, json=outcome)

    return handler


@pytest.fixture(autouse=True)
def _ai_env(monkeypatch):
    monkeypatch.setattr(llm_client.settings, "mock_ai", False)
    monkeypatch.setattr(llm_client.settings, "gemini_api_key", "test-key-not-secret")
    monkeypatch.setattr(llm_client.settings, "ai_model_chain", ",".join(CHAIN))
    monkeypatch.setattr(llm_client.settings, "ai_model_cooldown_seconds", 0.2)
    monkeypatch.setattr(llm_client, "_failover_backoff", _noop_backoff)
    model_failover.reset_chain()
    yield
    model_failover.reset_chain()


async def _noop_backoff(attempt: int) -> None:
    return None


class _HandlerHolder:
    """Mutable holder so re-patching mid-test swaps behaviour cleanly."""

    handler: object = None


def _patch_client(monkeypatch, handler):
    """Make llm_client use a mock-transport client."""

    holder = getattr(_patch_client, "_holder", None)
    if holder is None:
        holder = _HandlerHolder()
        _patch_client._holder = holder
    holder.handler = handler

    real_async_client = httpx.AsyncClient

    def _factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(holder.handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(llm_client.httpx, "AsyncClient", _factory)


class TestFailoverScenarios:
    async def test_1_primary_model_works(self, monkeypatch):
        handler = _script_handler({"gemini-3.8-flash": {"ok": _gemini_body('{"summary": "fine"}')}})
        _patch_client(monkeypatch, handler)

        result = await llm_client.complete_json(
            system_prompt="s", user_prompt="u", mock_payload={"summary": "fine"}
        )

        assert result.model == "gemini-3.8-flash"
        assert result.used_mock is False
        assert result.payload == {"summary": "fine"}

    async def test_2_primary_503_falls_back(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (503, {"error": {"message": "unavailable"}}),
                "gemini-3.6-flash": {"ok": _gemini_body('{"summary": "fallback-1"}')},
            }
        )
        _patch_client(monkeypatch, handler)

        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")

        assert result.model == "gemini-3.6-flash"
        assert result.payload == {"summary": "fallback-1"}
        states = {s.name: s for s in model_failover.get_chain().models}
        assert states["gemini-3.8-flash"].is_available is False  # breaker open
        assert states["gemini-3.6-flash"].is_available is True

    async def test_3_primary_429_falls_back(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (429, {"error": {"message": "quota"}}),
                "gemini-3.6-flash": {"ok": _gemini_body('{"summary": "rate-limited-fallback"}')},
            }
        )
        _patch_client(monkeypatch, handler)

        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")

        assert result.model == "gemini-3.6-flash"
        assert result.payload == {"summary": "rate-limited-fallback"}

    async def test_4_primary_timeout_falls_back(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": httpx.ReadTimeout("timeout", request=None),
                "gemini-3.6-flash": {"ok": _gemini_body('{"summary": "after-timeout"}')},
            }
        )
        _patch_client(monkeypatch, handler)

        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")

        assert result.model == "gemini-3.6-flash"
        assert result.payload == {"summary": "after-timeout"}

    async def test_5_first_fallback_fails_second_succeeds(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (503, {"error": {"message": "down"}}),
                "gemini-3.6-flash": (500, {"error": {"message": "broken"}}),
                "gemini-3.5-flash-lite": {"ok": _gemini_body('{"summary": "third-serves"}')},
            }
        )
        _patch_client(monkeypatch, handler)

        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")

        assert result.model == "gemini-3.5-flash-lite"
        assert result.payload == {"summary": "third-serves"}
        states = {s.name: s for s in model_failover.get_chain().models}
        assert states["gemini-3.8-flash"].is_available is False
        assert states["gemini-3.6-flash"].is_available is False
        assert states["gemini-3.5-flash-lite"].is_available is True

    async def test_6_second_fallback_succeeds_after_two_failures(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (503, {"error": {"message": "down"}}),
                "gemini-3.6-flash": (429, {"error": {"message": "quota"}}),
                "gemini-3.5-flash-lite": {"ok": _gemini_body('{"summary": "recovered-by-lite"}')},
            }
        )
        _patch_client(monkeypatch, handler)

        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")

        assert result.model == "gemini-3.5-flash-lite"
        assert result.payload == {"summary": "recovered-by-lite"}

    async def test_all_models_fail_returns_sanitized_error(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (503, {"error": {"message": "raw-gemini-internal-detail"}}),
                "gemini-3.6-flash": (500, {"error": {"message": "raw-gemini-internal-detail-2"}}),
                "gemini-3.5-flash-lite": (502, {"error": {"message": "raw-gemini-internal-detail-3"}}),
                "gemini-3.1-flash-lite": (504, {"error": {"message": "raw-gemini-internal-detail-4"}}),
            }
        )
        _patch_client(monkeypatch, handler)

        with pytest.raises(llm_client.LLMError) as exc_info:
            await llm_client.complete_json(system_prompt="s", user_prompt="u")

        message = str(exc_info.value)
        # Raw Gemini error text and the API key must never surface.
        assert "raw-gemini-internal-detail" not in message
        assert "test-key-not-secret" not in message
        assert "temporarily unavailable" in message


class TestCircuitBreaker:
    async def test_failed_model_skipped_while_cooldown_active(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (503, {"error": {"message": "down"}}),
                "gemini-3.6-flash": {"ok": _gemini_body('{"summary": "fallback"}')},
            }
        )
        _patch_client(monkeypatch, handler)

        await llm_client.complete_json(system_prompt="s", user_prompt="u")
        assert model_failover.get_chain().models[0].is_available is False

        # Next request immediately after: primary still skipped, served by
        # fallback without waiting for the user to do anything.
        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")
        assert result.model == "gemini-3.6-flash"

    async def test_primary_recovers_after_cooldown(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (503, {"error": {"message": "down"}}),
                "gemini-3.6-flash": {"ok": _gemini_body('{"summary": "fallback"}')},
            }
        )
        _patch_client(monkeypatch, handler)

        await llm_client.complete_json(system_prompt="s", user_prompt="u")
        assert model_failover.get_chain().models[0].is_available is False

        # Let the cooldown elapse, then make the primary healthy again.
        await asyncio.sleep(0.25)
        handler = _script_handler({"gemini-3.8-flash": {"ok": _gemini_body('{"summary": "primary-back"}')}})
        _patch_client(monkeypatch, handler)

        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")
        assert result.model == "gemini-3.8-flash"  # recovered, used again automatically

    async def test_success_resets_breaker(self, monkeypatch):
        handler = _script_handler(
            {
                "gemini-3.8-flash": (503, {"error": {"message": "down"}}),
                "gemini-3.6-flash": {"ok": _gemini_body('{"summary": "fallback"}')},
            }
        )
        _patch_client(monkeypatch, handler)
        await llm_client.complete_json(system_prompt="s", user_prompt="u")

        # Healthy primary now: breaker must be closed and it serves directly.
        await asyncio.sleep(0.25)  # let the primary's cooldown elapse
        handler = _script_handler({"gemini-3.8-flash": {"ok": _gemini_body('{"summary": "primary-healthy"}')}})
        _patch_client(monkeypatch, handler)
        result = await llm_client.complete_json(system_prompt="s", user_prompt="u")
        assert result.model == "gemini-3.8-flash"


class TestChainConfig:
    def test_deprecated_models_rejected(self, monkeypatch):
        monkeypatch.setattr(model_failover.settings, "ai_model_chain", "gemini-2.0-flash,gemini-3.8-flash")
        chain = model_failover.configured_chain()
        assert chain == ["gemini-3.8-flash"]  # deprecated ID filtered out

    def test_unknown_models_rejected(self, monkeypatch):
        monkeypatch.setattr(
            model_failover.settings, "ai_model_chain", "gemini-3.8-flash,some-unreleased-model"
        )
        chain = model_failover.configured_chain()
        assert chain == ["gemini-3.8-flash"]

    def test_empty_chain_uses_default(self, monkeypatch):
        monkeypatch.setattr(model_failover.settings, "ai_model_chain", "")
        chain = model_failover.configured_chain()
        assert chain == model_failover.default_chain()

    def test_all_invalid_falls_back_to_default(self, monkeypatch):
        monkeypatch.setattr(model_failover.settings, "ai_model_chain", "bogus-model-x,bogus-model-y")
        chain = model_failover.configured_chain()
        assert chain == model_failover.default_chain()


class TestStreamingFailover:
    async def test_stream_fails_over_before_any_token(self, monkeypatch):
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            model = request.url.path.split("/")[3].split(":")[0]
            calls.append(model)
            if model == "gemini-3.8-flash":
                return httpx.Response(503, json={"error": {"message": "down"}})
            return httpx.Response(
                200,
                text=(
                    "data: " + json.dumps(_gemini_body("hello "))
                    + "\n\ndata: " + json.dumps(_gemini_body("world")) + "\n\n"
                ),
                headers={"content-type": "text/event-stream"},
            )

        _patch_client(monkeypatch, handler)

        received: list[str] = []
        async for delta in llm_client.stream_text(system_prompt="s", user_prompt="u"):
            received.append(delta)

        assert received == ["hello ", "world"]
        assert calls == ["gemini-3.8-flash", "gemini-3.6-flash"]
        states = {s.name: s for s in model_failover.get_chain().models}
        assert states["gemini-3.8-flash"].is_available is False

    async def test_stream_interrupted_after_tokens_raises_clean_error(self, monkeypatch):
        received: list[str] = []

        class _RaisingStream(httpx.AsyncByteStream):
            """Yields the first SSE chunk, then the connection drops."""

            def __init__(self, prefix: str) -> None:
                self.prefix = prefix

            async def __aiter__(self):
                yield self.prefix.encode()
                raise httpx.ReadError("connection dropped", request=None)

        def handler(request: httpx.Request) -> httpx.Response:
            model = request.url.path.split("/")[3].split(":")[0]
            if model == "gemini-3.8-flash":
                prefix = "data: " + json.dumps(_gemini_body("partial ")) + "\n\n"
                return httpx.Response(
                    200,
                    content=_RaisingStream(prefix),
                    headers={"content-type": "text/event-stream"},
                )
            return httpx.Response(503, json={"error": {"message": "down"}})

        _patch_client(monkeypatch, handler)

        with pytest.raises(llm_client.LLMError) as exc_info:
            async for delta in llm_client.stream_text(system_prompt="s", user_prompt="u"):
                received.append(delta)

        assert received == ["partial "]
        assert "interrupted" in str(exc_info.value)


class TestMockModeUntouched:
    async def test_mock_mode_bypasses_chain(self, monkeypatch):
        monkeypatch.setattr(llm_client.settings, "mock_ai", True)
        result = await llm_client.complete_json(
            system_prompt="s", user_prompt="u", mock_payload={"mocked": True}
        )
        assert result.used_mock is True
        assert result.payload == {"mocked": True}
        assert result.model.startswith("mock:")
