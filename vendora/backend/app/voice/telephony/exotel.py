"""Exotel adapter (India CPaaS: ExoML legs + bridges + AgentStream).

Documented surface used here (developer.exotel.com / docs.exotel.com, read 2026-12-03):

* `POST /v2/accounts/{sid}/legs` — create an outbound leg (`contact_uri`, `exophone`,
  `leg_event_endpoint`, `timeout`, `time_limit`, `custom_param`).
* `POST /legs/{LegSID}/actions` — `{action_custom_param, exoml}` for `Hold`, `UnHold`,
  `Mute`, `Unmute`, `JoinBridge`, `LeaveBridge`, `StartStream`, `StopStream`, `StartSay`,
  `StartRecording`, `Hangup`.
* `POST /bridges` — create the conference bridge; legs join with `JoinBridge`.
* `GET /legs/{LegSID}/external_events` — poll leg events.

Two hard constraints are enforced by this adapter:

1. ExoML legs require `leg_event_endpoint` to be a **gRPC** endpoint (`grpc://…`).
   The protobuf contract is not public, so the adapter refuses to dial until
   `EXOTEL_LEG_EVENT_ENDPOINT` is configured and validated with Exotel. Until then the
   service can still run on the mock or Twilio provider.
2. Exotel has no speech recognition or TTS. Real-time conversation needs the
   bidirectional AgentStream WebSocket plus our own STT/TTS (`VOICE_SPEECH_MODE=media_stream`).

The ExoML snippets below follow the published action reference but must be validated in an
Exotel sandbox before production traffic.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import httpx

from app.config import settings
from app.voice.telephony.base import (
    ConferenceJoinOptions,
    ProviderCall,
    ProviderConference,
    ProviderEvent,
    TelephonyError,
    TelephonyProvider,
)

_TIMEOUT = httpx.Timeout(20.0, connect=10.0)

#: Exotel event names → normalised event types.
EXOTEL_EVENT_MAP = {
    "leg_initiated": "call.initiated",
    "leg_ringing": "call.ringing",
    "leg_connected": "call.answered",
    "leg_terminated": "call.completed",
    "leg_failed": "call.failed",
    "hold_success": "hold.started",
    "unhold_success": "hold.ended",
    "dial_success": "call.answered",
    "dial_failed": "call.failed",
}


def _exoml(inner: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{inner}</Response>'


def _attr(value: str) -> str:
    return xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


class ExotelTelephony(TelephonyProvider):
    name = "exotel"
    supports_speech_turns = False  # Exotel has no STT/TTS of its own
    supports_media_stream = True  # AgentStream bidirectional WebSocket
    supports_hold = True
    supports_conference = True
    supports_recording = True
    supports_vendor_hold_during_buyer_call = True

    # --- health -----------------------------------------------------------
    def missing_credentials(self) -> list[str]:
        missing = []
        if not settings.exotel_api_key:
            missing.append("EXOTEL_API_KEY")
        if not settings.exotel_api_token:
            missing.append("EXOTEL_API_TOKEN")
        if not settings.exotel_account_sid:
            missing.append("EXOTEL_ACCOUNT_SID")
        if not settings.exotel_caller_id:
            missing.append("EXOTEL_CALLER_ID")
        if not settings.exotel_leg_event_endpoint:
            missing.append("EXOTEL_LEG_EVENT_ENDPOINT")
        return missing

    def _auth(self) -> tuple[str, str]:
        return settings.exotel_api_key, settings.exotel_api_token

    def _url(self, path: str) -> str:
        base = settings.exotel_cpaas_base_url.rstrip("/")
        return f"{base}/v2/accounts/{settings.exotel_account_sid}{path}"

    async def _request(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        missing = self.missing_credentials()
        if missing:
            raise TelephonyError(
                "provider_not_configured", f"Exotel credentials missing: {', '.join(missing)}"
            )
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, auth=self._auth()) as client:
                response = await client.request(method, self._url(path), json=json_body, params=params)
        except httpx.HTTPError as exc:
            raise TelephonyError("provider_network_error", f"Exotel request failed: {exc}", retryable=True) from exc
        if response.status_code >= 400:
            retryable = response.status_code == 429 or response.status_code >= 500
            raise TelephonyError(
                f"provider_http_{response.status_code}",
                f"Exotel returned {response.status_code}: {response.text[:300]}",
                retryable=retryable,
            )
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {}

    async def _action(self, leg_sid: str, inner: str, **custom: Any) -> dict[str, Any]:
        body: dict[str, Any] = {"exoml": _exoml(inner)}
        if custom:
            body["action_custom_param"] = json.dumps(custom)[:200]
        return await self._request("POST", f"/legs/{leg_sid}/actions", json_body=body)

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
        if not settings.exotel_leg_event_endpoint.startswith("grpc://"):
            raise TelephonyError(
                "leg_event_endpoint_required",
                "ExoML legs deliver events over gRPC. Set EXOTEL_LEG_EVENT_ENDPOINT to a validated "
                "grpc:// endpoint (or use the Twilio/mock provider).",
            )
        body = {
            "contact_uri": to,
            "exophone": settings.exotel_caller_id,
            "leg_event_endpoint": settings.exotel_leg_event_endpoint,
            "network_type": "pstn",
            "ring_timeout": ring_timeout,
            "timeout": ring_timeout,
            "time_limit": 14400,
            "custom_param": json.dumps(metadata or {})[:200],
        }
        payload = await self._request("POST", "/legs", json_body=body)
        leg_sid = str(payload.get("leg_sid") or payload.get("LegSID") or payload.get("sid") or "")
        if not leg_sid:
            raise TelephonyError("provider_bad_response", "Exotel did not return a leg SID", retryable=True)
        if url:
            await self.update_call(leg_sid, url=url)
        return ProviderCall(
            provider_call_id=leg_sid,
            status=str(payload.get("status", "queued")),
            to=to,
            from_=settings.exotel_caller_id,
            raw=payload,
        )

    async def update_call(self, call_id: str, *, url: str | None = None, twiml: str | None = None) -> None:
        if url and not twiml:
            # ExoML legs are API-driven: fetch our own instructions and push them as an action.
            try:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                    response = await client.get(url)
                response.raise_for_status()
                twiml = response.text
            except httpx.HTTPError as exc:
                raise TelephonyError("instruction_fetch_failed", f"Could not load call instructions: {exc}", retryable=True) from exc
        if not twiml:
            return
        body = twiml
        # Accept either a full <Response> document or a bare fragment.
        if "<Response" not in body:
            body = _exoml(body)
        await self._request("POST", f"/legs/{call_id}/actions", json_body={"exoml": body})

    async def hangup(self, call_id: str) -> None:
        try:
            await self._action(call_id, "<Hangup/>")
        except TelephonyError as exc:
            if exc.code not in {"provider_http_404", "provider_http_409"}:
                raise

    # --- hold / mute ------------------------------------------------------
    async def hold(self, call_id: str, *, music_url: str | None = None, conference_id: str | None = None) -> None:
        url = music_url or self.hold_music_url()
        inner = f"<Hold><StartPlay>{xml_escape(url)}</StartPlay></Hold>" if url else "<Hold/>"
        await self._action(call_id, inner, action="hold", conference_id=conference_id or "")

    async def unhold(self, call_id: str, *, conference_id: str | None = None) -> None:
        await self._action(call_id, "<UnHold/>", action="unhold", conference_id=conference_id or "")

    async def set_mute(self, call_id: str, muted: bool, *, conference_id: str | None = None) -> None:
        verb = "Mute" if muted else "Unmute"
        await self._action(call_id, f'<{verb} direction="both"/>', action=verb.lower())

    # --- conference -------------------------------------------------------
    async def create_conference(self, friendly_name: str) -> ProviderConference:
        payload = await self._request("POST", "/bridges", json_body={"friendly_name": friendly_name})
        bridge_sid = str(payload.get("bridge_sid") or payload.get("BridgeSID") or payload.get("sid") or "")
        if not bridge_sid:
            raise TelephonyError("provider_bad_response", "Exotel did not return a bridge SID", retryable=True)
        return ProviderConference(provider_conference_id=bridge_sid, friendly_name=friendly_name, raw=payload)

    async def join_conference(
        self, call_id: str, conference_id: str, options: ConferenceJoinOptions | None = None
    ) -> None:
        opts = options or ConferenceJoinOptions()
        absorb = "true" if opts.beep else "false"
        await self._action(
            call_id,
            f'<JoinBridge bridgeSid="{_attr(conference_id)}" absorbDtmf="{absorb}"/>',
            action="join_bridge",
        )
        if opts.muted:
            await self.set_mute(call_id, True, conference_id=conference_id)
        if opts.hold:
            await self.hold(call_id, music_url=opts.hold_url, conference_id=conference_id)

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
        if hold is True:
            await self.hold(call_id, music_url=hold_url, conference_id=conference_id)
        elif hold is False:
            await self.unhold(call_id, conference_id=conference_id)
        if muted is not None:
            await self.set_mute(call_id, muted, conference_id=conference_id)

    async def leave_conference(self, conference_id: str, call_id: str) -> None:
        try:
            await self._action(call_id, "<LeaveBridge/>", action="leave_bridge", bridge_sid=conference_id)
        except TelephonyError as exc:
            if exc.code not in {"provider_http_404", "provider_http_409"}:
                raise

    async def end_conference(self, conference_id: str, *, leg_ids: tuple[str, ...] | list[str] = ()) -> None:
        for leg_id in leg_ids:
            await self.hangup(leg_id)

    # --- speech / media ---------------------------------------------------
    async def say(self, call_id: str, text: str, *, language: str | None = None) -> None:
        lang = language or settings.voice_agent_language
        await self._action(call_id, f'<StartSay language="{_attr(lang)}">{xml_escape(text)}</StartSay>')

    async def start_media_stream(self, call_id: str, url: str) -> None:
        await self._action(
            call_id, f'<StartStream url="{_attr(url)}" streamType="bidirectional"/>', action="start_stream"
        )

    async def announce_and_end(self, call_id: str, text: str, *, language: str | None = None) -> None:
        # `StartSay` is non-blocking, so give the announcement time before hanging up.
        await self.say(call_id, text, language=language)
        await asyncio.sleep(5)
        await self.hangup(call_id)

    async def poll_events(self, call_id: str) -> list[ProviderEvent]:
        payload = await self._request("GET", f"/legs/{call_id}/external_events")
        events = payload.get("events") if isinstance(payload, dict) else payload
        normalised: list[ProviderEvent] = []
        for item in events or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("event_type") or item.get("event") or item.get("name") or "unknown")
            normalised.append(
                ProviderEvent(
                    type=EXOTEL_EVENT_MAP.get(name, f"exotel.{name}"),
                    leg_id=call_id,
                    status=str(item.get("status")) if item.get("status") else None,
                    reason=str(item.get("reason") or item.get("hangup_cause_code") or "") or None,
                    raw=item,
                )
            )
        return normalised

    # --- recording --------------------------------------------------------
    async def start_recording(self, call_id: str, *, status_callback: str | None = None) -> str:
        storage_url = settings.exotel_recording_storage_url
        if not storage_url:
            raise TelephonyError(
                "recording_not_configured",
                "Exotel recording needs EXOTEL_RECORDING_STORAGE_URL (an S3/HTTPS destination agreed with Exotel).",
            )
        await self._action(
            call_id,
            f'<StartRecording direction="both" format="mp3" channel="stereo" storageType="https" '
            f'storageURL="{_attr(storage_url)}"/>',
            action="start_recording",
        )
        return f"exotel-recording:{call_id}"

    async def stop_recording(self, call_id: str, recording_id: str) -> None:
        await self._action(call_id, "<StopRecording/>", action="stop_recording")

    # --- webhooks ---------------------------------------------------------
    def verify_webhook(self, *, url: str, params: dict[str, str], signature: str | None, body: bytes) -> bool:
        """Exotel does not sign callbacks; a shared-secret HMAC header is required.

        Configure Exotel (or an API gateway in front of it) to send
        `X-Vendora-Voice-Signature: HMAC-SHA256(raw_body, VOICE_WEBHOOK_SECRET)`.
        The API layer additionally requires the signed per-call URL token.
        """
        if not signature:
            return False
        expected = hmac.new(
            settings.voice_webhook_secret.encode("utf-8"), body or b"", hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def hold_music_url(self) -> str | None:
        return settings.exotel_hold_music_url or None


__all__ = ["EXOTEL_EVENT_MAP", "ExotelTelephony"]
