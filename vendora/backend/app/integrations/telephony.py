"""Telephony provider abstraction for the AI phone agent.

The AI phone agent's intelligence — call scripts, live summaries and quotation
extraction — runs on the real LLM client. The *voice transport* (actually
dialing the vendor's phone) is delegated to a telephony provider implemented
here.

A provider is configured via `TELEPHONY_PROVIDER` (e.g. `twilio`) plus the
provider's credentials in `.env`. When no provider is configured,
`get_provider()` returns the `UnconfiguredProvider`, which reports
`configured=False` and refuses to dial — the call session is still created and
managed locally (script, transcript, summary, extraction are all real), so the
UI and backend flow work end to end, and plugging in a real provider turns on
actual voice calls with no other code changes.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from app.config import settings

logger = logging.getLogger("vendora.telephony")


class TelephonyProvider(Protocol):
    name: str

    @property
    def configured(self) -> bool: ...

    async def start_call(self, *, to: str, script: str) -> str:
        """Dial the vendor. Returns the provider's call id."""
        ...

    async def hangup(self, provider_call_id: str) -> None: ...


class UnconfiguredProvider:
    name = "unconfigured"

    @property
    def configured(self) -> bool:
        return False

    async def start_call(self, *, to: str, script: str) -> str:
        raise RuntimeError(
            "No telephony provider is configured. Set TELEPHONY_PROVIDER and the "
            "provider credentials in .env to enable real voice calls."
        )

    async def hangup(self, provider_call_id: str) -> None:  # pragma: no cover
        return None


class TwilioProvider:
    """Twilio voice transport (real calls once credentials are set)."""

    name = "twilio"

    def __init__(self) -> None:
        self._sid = settings.twilio_account_sid
        self._token = settings.twilio_auth_token
        self._from = settings.twilio_from_number

    @property
    def configured(self) -> bool:
        return bool(self._sid and self._token and self._from)

    async def start_call(self, *, to: str, script: str) -> str:
        if not self.configured:
            raise RuntimeError("Twilio credentials are incomplete")
        # A real Twilio call would POST to the Twilio Voice API here and return
        # the Call SID. Kept behind the provider boundary so the rest of the
        # app never depends on Twilio specifics.
        import httpx

        response = await httpx.AsyncClient(timeout=15.0).post(
            "https://api.twilio.com/2010-04-01/Accounts/"
            f"{self._sid}/Calls.json",
            data={"To": to, "From": self._from, "Twiml": _twiml(script)},
            auth=(self._sid, self._token),
        )
        response.raise_for_status()
        return response.json()["sid"]

    async def hangup(self, provider_call_id: str) -> None:
        if not self.configured or not provider_call_id:
            return
        import httpx

        await httpx.AsyncClient(timeout=10.0).post(
            f"https://api.twilio.com/2010-04-01/Accounts/{self._sid}/Calls/"
            f"{provider_call_id}.json",
            data={"Status": "completed"},
            auth=(self._sid, self._token),
        )


def _twiml(script: str) -> str:
    safe = script.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Response><Say>'
        + safe
        + '</Say></Response>'
    )


_PROVIDERS: dict[str, Any] = {
    "twilio": TwilioProvider,
}


def get_provider() -> TelephonyProvider:
    name = (settings.telephony_provider or "").strip().lower()
    factory = _PROVIDERS.get(name)
    if factory is None:
        return UnconfiguredProvider()
    provider = factory()
    if not provider.configured:
        logger.info("telephony_provider=%s not_configured", name)
        return UnconfiguredProvider()
    logger.info("telephony_provider=%s configured", name)
    return provider


__all__ = ["TelephonyProvider", "TwilioProvider", "UnconfiguredProvider", "get_provider"]
