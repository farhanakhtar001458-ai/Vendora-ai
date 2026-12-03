"""Provider registry for AI voice procurement telephony."""

from __future__ import annotations

from functools import lru_cache

from app.config import settings
from app.voice.telephony.base import (
    ConferenceJoinOptions,
    ProviderCall,
    ProviderConference,
    ProviderEvent,
    TelephonyError,
    TelephonyProvider,
)
from app.voice.telephony.exotel import ExotelTelephony
from app.voice.telephony.mock import MockTelephony
from app.voice.telephony.twilio import TwilioTelephony

_PROVIDERS: dict[str, type[TelephonyProvider]] = {
    "mock": MockTelephony,
    "twilio": TwilioTelephony,
    "exotel": ExotelTelephony,
}


@lru_cache(maxsize=4)
def _build(name: str) -> TelephonyProvider:
    try:
        return _PROVIDERS[name]()
    except KeyError as exc:  # pragma: no cover - guarded by config validation
        raise TelephonyError("unknown_provider", f"Unknown voice provider: {name}") from exc


def get_telephony_provider(name: str | None = None) -> TelephonyProvider:
    """Return the singleton adapter for `name` (default: `VOICE_PROVIDER`)."""
    return _build((name or settings.voice_provider_name).strip().lower())


def reset_mock_telephony() -> MockTelephony:
    """Replace the mock singleton with a fresh instance (tests / simulator)."""
    _build.cache_clear()
    provider = get_telephony_provider("mock")
    assert isinstance(provider, MockTelephony)
    return provider


__all__ = [
    "ConferenceJoinOptions",
    "ExotelTelephony",
    "MockTelephony",
    "ProviderCall",
    "ProviderConference",
    "ProviderEvent",
    "TelephonyError",
    "TelephonyProvider",
    "TwilioTelephony",
    "get_telephony_provider",
    "reset_mock_telephony",
]
