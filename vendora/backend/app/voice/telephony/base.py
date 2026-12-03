"""Provider-neutral telephony interface for AI voice procurement.

The conversation engine never imports a provider SDK. It talks to the small
:class:`TelephonyProvider` surface below; `mock`, `twilio` and `exotel` adapters
implement it. Swapping providers therefore never touches call logic.

Capability flags let the service refuse to run a workflow a provider cannot honour
(for example a vendor leg that cannot be held while the buyer is dialled).
"""

from __future__ import annotations

import abc
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

VOICE_ROLES = ("VENDOR", "BUYER", "AI_AGENT")


class TelephonyError(RuntimeError):
    """A provider call failed. `retryable` drives the retry policy."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(slots=True)
class ProviderCall:
    provider_call_id: str
    status: str  # queued | ringing | in-progress | completed | failed | busy | no-answer
    to: str | None = None
    from_: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProviderConference:
    provider_conference_id: str
    friendly_name: str
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProviderEvent:
    """A normalised provider event (webhook, poll response, or media-stream frame)."""

    type: str
    #: call.initiated | call.ringing | call.answered | call.completed | call.failed |
    #: speech | dtmf | conference.joined | conference.left | conference.ended |
    #: recording.available | hold.started | hold.ended
    call_id: uuid.UUID | None = None
    role: str | None = None
    leg_id: str | None = None
    status: str | None = None
    text: str | None = None
    confidence: float | None = None
    reason: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ConferenceJoinOptions:
    muted: bool = False
    #: When False the participant waits in the bridge without starting it (vendor on hold).
    start_on_enter: bool = True
    end_on_exit: bool = False
    beep: bool = False
    hold: bool = False
    hold_url: str | None = None


class TelephonyProvider(abc.ABC):
    """Outbound calling, hold, conference and recording operations."""

    name: str = "base"
    supports_speech_turns: bool = False
    supports_media_stream: bool = False
    supports_hold: bool = True
    supports_conference: bool = True
    supports_recording: bool = False
    #: True when the provider can keep the vendor leg alive on hold while a second
    #: leg (the buyer) is dialled and bridged. Mandatory for this product.
    supports_vendor_hold_during_buyer_call: bool = True

    # --- health -----------------------------------------------------------
    @abc.abstractmethod
    def missing_credentials(self) -> list[str]:
        """Environment variable names that still have to be configured."""

    def is_ready(self) -> bool:
        return not self.missing_credentials()

    # --- outbound calls ---------------------------------------------------
    @abc.abstractmethod
    async def place_call(
        self,
        to: str,
        *,
        url: str,
        status_callback: str | None = None,
        ring_timeout: int = 30,
        metadata: dict[str, Any] | None = None,
    ) -> ProviderCall:
        """Dial `to` and hand call control to the TwiML/ExoML at `url`.

        `ring_timeout` is the provider ring timeout in seconds, not an asyncio timeout.
        """

    @abc.abstractmethod
    async def update_call(self, call_id: str, *, url: str | None = None, twiml: str | None = None) -> None:
        """Redirect a live call to new instructions."""

    @abc.abstractmethod
    async def hangup(self, call_id: str) -> None:
        """End a leg."""

    # --- hold / mute ------------------------------------------------------
    @abc.abstractmethod
    async def hold(self, call_id: str, *, music_url: str | None = None, conference_id: str | None = None) -> None:
        """Put a leg on hold (music-on-hold) without disconnecting it."""

    @abc.abstractmethod
    async def unhold(self, call_id: str, *, conference_id: str | None = None) -> None:
        """Take a leg off hold (it stays on the same bridge)."""

    @abc.abstractmethod
    async def set_mute(self, call_id: str, muted: bool, *, conference_id: str | None = None) -> None:
        """Mute or unmute a leg."""

    # --- conference -------------------------------------------------------
    @abc.abstractmethod
    async def create_conference(self, friendly_name: str) -> ProviderConference:
        ...

    @abc.abstractmethod
    async def join_conference(
        self, call_id: str, conference_id: str, options: ConferenceJoinOptions | None = None
    ) -> None:
        ...

    @abc.abstractmethod
    async def update_participant(
        self,
        conference_id: str,
        call_id: str,
        *,
        hold: bool | None = None,
        hold_url: str | None = None,
        muted: bool | None = None,
        end_conference_on_exit: bool | None = None,
    ) -> None:
        ...

    @abc.abstractmethod
    async def leave_conference(self, conference_id: str, call_id: str) -> None:
        ...

    @abc.abstractmethod
    async def end_conference(self, conference_id: str, *, leg_ids: Sequence[str] = ()) -> None:
        """End the bridge and hang up `leg_ids` (providers that need explicit legs)."""

    # --- speech / media ---------------------------------------------------
    async def say(self, call_id: str, text: str, *, language: str | None = None) -> None:
        """Speak `text` on a leg using the provider's own TTS."""
        raise TelephonyError("say_unsupported", f"{self.name} cannot speak on a leg directly")

    async def start_media_stream(self, call_id: str, url: str) -> None:
        """Attach a bidirectional audio WebSocket to a live leg."""
        raise TelephonyError("media_stream_unsupported", f"{self.name} has no media stream")

    async def announce_and_end(self, call_id: str, text: str, *, language: str | None = None) -> None:
        """Speak a final message on a leg and then hang it up."""
        await self.say(call_id, text, language=language)
        await self.hangup(call_id)

    async def poll_events(self, call_id: str) -> list[ProviderEvent]:
        """Fetch pending events for a leg (providers without push webhooks)."""
        return []

    # --- recording --------------------------------------------------------
    async def start_recording(self, call_id: str, *, status_callback: str | None = None) -> str:
        raise TelephonyError("recording_unsupported", f"{self.name} does not support recording")

    async def stop_recording(self, call_id: str, recording_id: str) -> None:
        raise TelephonyError("recording_unsupported", f"{self.name} does not support recording")

    # --- webhooks ---------------------------------------------------------
    @abc.abstractmethod
    def verify_webhook(self, *, url: str, params: dict[str, str], signature: str | None, body: bytes) -> bool:
        """Constant-time verification of a provider callback."""

    # --- speech -----------------------------------------------------------
    def speech_options(self, language: str) -> dict[str, Any]:
        """Provider speech-recognition options (only used in `provider` speech mode)."""
        return {"language": language}

    def hold_music_url(self) -> str | None:
        return None


__all__ = [
    "VOICE_ROLES",
    "ConferenceJoinOptions",
    "ProviderCall",
    "ProviderConference",
    "ProviderEvent",
    "TelephonyError",
    "TelephonyProvider",
]
