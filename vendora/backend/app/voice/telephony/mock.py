"""In-memory telephony provider used by tests, local development and the simulator.

It never touches the network. Every action is recorded in :attr:`MockTelephony.calls`,
:attr:`MockTelephony.conferences` and :attr:`MockTelephony.actions` so tests can assert
on the exact sequence (dial → hold → conference → dial buyer → join) without placing a
real call. The production configuration gate refuses to boot with this provider.
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import uuid
from dataclasses import asdict
from typing import Any

from app.config import settings
from app.voice.telephony.base import (
    ConferenceJoinOptions,
    ProviderCall,
    ProviderConference,
    TelephonyError,
    TelephonyProvider,
)


class MockTelephony(TelephonyProvider):
    name = "mock"
    supports_speech_turns = True
    supports_media_stream = True
    supports_hold = True
    supports_conference = True
    supports_recording = True

    def __init__(self) -> None:
        self.calls: dict[str, dict[str, Any]] = {}
        self.conferences: dict[str, dict[str, Any]] = {}
        self.recordings: dict[str, str] = {}
        self.actions: list[tuple[str, str, dict[str, Any]]] = []
        self._ids = itertools.count(1)
        #: Test hook: make the next `place_call` fail with this code.
        self.fail_next_call: str | None = None
        self.fail_next_conference: str | None = None
        self.fail_next_join: str | None = None

    # --- helpers ----------------------------------------------------------
    def _record(self, action: str, target: str, **details: Any) -> None:
        self.actions.append((action, target, details))

    def _next_id(self, prefix: str) -> str:
        return f"MOCK-{prefix}-{self._ids.__next__():06d}"

    def call_status(self, call_id: str) -> str:
        return self.calls.get(call_id, {}).get("status", "unknown")

    # --- health -----------------------------------------------------------
    def missing_credentials(self) -> list[str]:
        return []

    # --- calls ------------------------------------------------------------
    async def place_call(
        self,
        to: str,
        *,
        url: str,
        status_callback: str | None = None,
        ring_timeout: int = 30,
        metadata: dict[str, Any] | None = None,
    ) -> ProviderCall:
        if self.fail_next_call:
            code, self.fail_next_call = self.fail_next_call, None
            raise TelephonyError(code, f"mock failure: {code}", retryable=code.startswith("provider_"))
        call_id = self._next_id("CALL")
        self.calls[call_id] = {
            "to": to,
            "url": url,
            "status_callback": status_callback,
            "ring_timeout": ring_timeout,
            "metadata": metadata or {},
            "status": "ringing",
            "muted": False,
            "on_hold": False,
            "conference_id": None,
        }
        self._record("place_call", call_id, to=to, url=url, metadata=metadata or {})
        return ProviderCall(provider_call_id=call_id, status="ringing", to=to, raw={"mock": True})

    async def update_call(self, call_id: str, *, url: str | None = None, twiml: str | None = None) -> None:
        call = self.calls.get(call_id)
        if call is None:
            raise TelephonyError("call_not_found", f"unknown call {call_id}")
        if url:
            call["url"] = url
        if twiml:
            call["twiml"] = twiml
        self._record("update_call", call_id, url=url, twiml=twiml)

    async def hangup(self, call_id: str) -> None:
        call = self.calls.get(call_id)
        if call is None:
            return  # already gone: hangup is idempotent
        call["status"] = "completed"
        call["conference_id"] = None
        call["on_hold"] = False
        self._record("hangup", call_id)

    # --- hold / mute ------------------------------------------------------
    async def hold(self, call_id: str, *, music_url: str | None = None, conference_id: str | None = None) -> None:
        call = self.calls.get(call_id)
        if call is None:
            raise TelephonyError("call_not_found", f"unknown call {call_id}")
        if call["status"] == "completed":
            raise TelephonyError("call_ended", f"call {call_id} already ended")
        call["on_hold"] = True
        call["hold_music_url"] = music_url
        self._sync_participant(call_id)
        self._record("hold", call_id, music_url=music_url, conference_id=conference_id)

    async def unhold(self, call_id: str, *, conference_id: str | None = None) -> None:
        call = self.calls.get(call_id)
        if call is None:
            raise TelephonyError("call_not_found", f"unknown call {call_id}")
        call["on_hold"] = False
        self._sync_participant(call_id)
        self._record("unhold", call_id, conference_id=conference_id)

    async def set_mute(self, call_id: str, muted: bool, *, conference_id: str | None = None) -> None:
        call = self.calls.get(call_id)
        if call is None:
            raise TelephonyError("call_not_found", f"unknown call {call_id}")
        call["muted"] = muted
        self._sync_participant(call_id)
        self._record("mute" if muted else "unmute", call_id, conference_id=conference_id)

    def _sync_participant(self, call_id: str) -> None:
        """Keep the conference roster in step with hold/mute changes on a leg."""
        call = self.calls[call_id]
        conference = self.conferences.get(call.get("conference_id"))
        participant = conference["participants"].get(call_id) if conference else None
        if participant is not None:
            participant["on_hold"] = call["on_hold"]
            participant["muted"] = call["muted"]

    # --- conference -------------------------------------------------------
    async def create_conference(self, friendly_name: str) -> ProviderConference:
        if self.fail_next_conference:
            code, self.fail_next_conference = self.fail_next_conference, None
            raise TelephonyError(code, f"mock failure: {code}", retryable=True)
        conference_id = self._next_id("CONF")
        self.conferences[conference_id] = {"friendly_name": friendly_name, "participants": {}}
        self._record("create_conference", conference_id, friendly_name=friendly_name)
        return ProviderConference(provider_conference_id=conference_id, friendly_name=friendly_name)

    async def join_conference(
        self, call_id: str, conference_id: str, options: ConferenceJoinOptions | None = None
    ) -> None:
        if self.fail_next_join:
            code, self.fail_next_join = self.fail_next_join, None
            raise TelephonyError(code, f"mock failure: {code}", retryable=True)
        conference = self.conferences.get(conference_id)
        call = self.calls.get(call_id)
        if conference is None or call is None:
            raise TelephonyError("conference_not_found", "unknown conference or call")
        opts = options or ConferenceJoinOptions()
        conference["participants"][call_id] = {
            "muted": opts.muted,
            "on_hold": opts.hold,
            "start_on_enter": opts.start_on_enter,
            "end_on_exit": opts.end_on_exit,
        }
        call["conference_id"] = conference_id
        call["status"] = "in-progress"
        call["on_hold"] = opts.hold
        call["muted"] = opts.muted
        self._record("join_conference", call_id, conference_id=conference_id, **asdict(opts))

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
        conference = self.conferences.get(conference_id)
        if conference is None or call_id not in conference["participants"]:
            raise TelephonyError("participant_not_found", "unknown conference participant")
        participant = conference["participants"][call_id]
        if hold is not None:
            participant["on_hold"] = hold
            self.calls[call_id]["on_hold"] = hold
        if muted is not None:
            participant["muted"] = muted
            self.calls[call_id]["muted"] = muted
        if end_conference_on_exit is not None:
            participant["end_on_exit"] = end_conference_on_exit
        self._record(
            "update_participant",
            call_id,
            conference_id=conference_id,
            hold=hold,
            muted=muted,
            end_conference_on_exit=end_conference_on_exit,
        )

    async def leave_conference(self, conference_id: str, call_id: str) -> None:
        conference = self.conferences.get(conference_id)
        if conference is None:
            return
        conference["participants"].pop(call_id, None)
        if call_id in self.calls:
            self.calls[call_id]["conference_id"] = None
        self._record("leave_conference", call_id, conference_id=conference_id)

    async def end_conference(self, conference_id: str, *, leg_ids: tuple[str, ...] | list[str] = ()) -> None:
        conference = self.conferences.get(conference_id)
        if conference is None:
            return
        targets = list(conference["participants"]) or list(leg_ids)
        for call_id in targets:
            await self.hangup(call_id)
        conference["participants"].clear()
        self._record("end_conference", conference_id, leg_ids=list(leg_ids))

    # --- speech / media ---------------------------------------------------
    async def say(self, call_id: str, text: str, *, language: str | None = None) -> None:
        if call_id not in self.calls:
            raise TelephonyError("call_not_found", f"unknown call {call_id}")
        self._record("say", call_id, text=text, language=language)

    async def start_media_stream(self, call_id: str, url: str) -> None:
        if call_id not in self.calls:
            raise TelephonyError("call_not_found", f"unknown call {call_id}")
        self.calls[call_id]["stream_url"] = url
        self._record("start_media_stream", call_id, url=url)

    async def announce_and_end(self, call_id: str, text: str, *, language: str | None = None) -> None:
        await self.say(call_id, text, language=language)
        await self.hangup(call_id)

    # --- recording --------------------------------------------------------
    async def start_recording(self, call_id: str, *, status_callback: str | None = None) -> str:
        recording_id = self._next_id("REC")
        self.recordings[call_id] = recording_id
        self._record("start_recording", call_id, recording_id=recording_id)
        return recording_id

    async def stop_recording(self, call_id: str, recording_id: str) -> None:
        self.recordings.pop(call_id, None)
        self._record("stop_recording", call_id, recording_id=recording_id)

    # --- webhooks ---------------------------------------------------------
    def verify_webhook(self, *, url: str, params: dict[str, str], signature: str | None, body: bytes) -> bool:
        """HMAC-SHA256 of the raw body with ``VOICE_WEBHOOK_SECRET``."""
        if not signature:
            return False
        expected = hmac.new(
            settings.voice_webhook_secret.encode("utf-8"), body or b"", hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    # --- speech -----------------------------------------------------------
    def speech_options(self, language: str) -> dict[str, Any]:
        return {"language": language, "model": "mock"}

    def hold_music_url(self) -> str | None:
        return None

    def new_stream_id(self) -> str:
        return f"MOCK-STREAM-{uuid.uuid4().hex[:12]}"


__all__ = ["MockTelephony"]
