"""Twilio adapter (Programmable Voice REST API, TwiML call control).

Verified against Twilio's documented endpoints:

* `POST /2010-04-01/Accounts/{sid}/Calls.json` — outbound call (`To`, `From`, `Url`,
  `StatusCallback`, `Timeout`).
* `POST /Calls/{sid}.json` — redirect a live call (`Url` / `Twiml`) or end it
  (`Status=completed`).
* `GET /Conferences.json?FriendlyName=…&Status=in-progress` — resolve the conference SID
  of a `<Conference>` bridge.
* `POST /Conferences/{sid}/Participants/{call_sid}.json` — `Hold`, `HoldUrl`, `Mute`,
  `EndConferenceOnExit`, `StartConferenceOnEnter`.
* `POST /Calls/{sid}/Recordings.json` — start recording.
* `X-Twilio-Signature` — HMAC-SHA1 of the request URL plus sorted form parameters.

Limitation: Twilio can only place outbound calls to India from a non-Indian number
(Twilio's India voice guidelines). The caller ID therefore looks international.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import httpx

from app.config import settings
from app.voice.telephony.base import (
    ConferenceJoinOptions,
    ProviderCall,
    ProviderConference,
    TelephonyError,
    TelephonyProvider,
)

API_ROOT = "https://api.twilio.com/2010-04-01"
_TIMEOUT = httpx.Timeout(20.0, connect=10.0)


def _twiml(inner: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{inner}</Response>'


def _attr(value: str) -> str:
    return xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


class TwilioTelephony(TelephonyProvider):
    name = "twilio"
    supports_speech_turns = True  # <Gather input="speech">
    supports_media_stream = True  # <Stream> (μ-law 8 kHz)
    supports_hold = True
    supports_conference = True
    supports_recording = True
    supports_vendor_hold_during_buyer_call = True

    # --- health -----------------------------------------------------------
    def missing_credentials(self) -> list[str]:
        missing = []
        if not settings.twilio_account_sid:
            missing.append("TWILIO_ACCOUNT_SID")
        if not settings.twilio_auth_token:
            missing.append("TWILIO_AUTH_TOKEN")
        if not settings.twilio_phone_number:
            missing.append("TWILIO_PHONE_NUMBER")
        return missing

    def _auth(self) -> tuple[str, str]:
        return settings.twilio_account_sid, settings.twilio_auth_token

    def _url(self, path: str) -> str:
        return f"{API_ROOT}/Accounts/{settings.twilio_account_sid}{path}"

    async def _request(self, method: str, path: str, *, data: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.missing_credentials():
            raise TelephonyError(
                "provider_not_configured",
                f"Twilio credentials missing: {', '.join(self.missing_credentials())}",
            )
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, auth=self._auth()) as client:
                response = await client.request(method, self._url(path), data=data or {})
        except httpx.HTTPError as exc:
            raise TelephonyError("provider_network_error", f"Twilio request failed: {exc}", retryable=True) from exc
        if response.status_code >= 400:
            detail = response.text[:300]
            retryable = response.status_code == 429 or response.status_code >= 500
            raise TelephonyError(
                f"provider_http_{response.status_code}", f"Twilio returned {response.status_code}: {detail}", retryable=retryable
            )
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {}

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
        data: dict[str, Any] = {
            "To": to,
            "From": settings.twilio_phone_number,
            "Url": url,
            "Timeout": ring_timeout,
        }
        if status_callback:
            data["StatusCallback"] = status_callback
            data["StatusCallbackEvent"] = "initiated ringing answered completed"
        payload = await self._request("POST", "/Calls.json", data=data)
        return ProviderCall(
            provider_call_id=str(payload.get("sid", "")),
            status=str(payload.get("status", "queued")),
            to=to,
            from_=settings.twilio_phone_number,
            raw=payload,
        )

    async def update_call(self, call_id: str, *, url: str | None = None, twiml: str | None = None) -> None:
        data: dict[str, Any] = {}
        if url:
            data["Url"] = url
        if twiml:
            data["Twiml"] = twiml
        if not data:
            return
        await self._request("POST", f"/Calls/{call_id}.json", data=data)

    async def hangup(self, call_id: str) -> None:
        try:
            await self._request("POST", f"/Calls/{call_id}.json", data={"Status": "completed"})
        except TelephonyError as exc:
            # A call that already ended is not an error: hangup must stay idempotent.
            if exc.code == "provider_http_404":
                return
            raise

    # --- conference -------------------------------------------------------
    async def create_conference(self, friendly_name: str) -> ProviderConference:
        """Twilio conferences are created by the first `<Conference>` dial.

        The friendly name *is* the bridge identifier; the SID is resolved on demand.
        """
        if self.missing_credentials():
            raise TelephonyError(
                "provider_not_configured",
                f"Twilio credentials missing: {', '.join(self.missing_credentials())}",
            )
        return ProviderConference(provider_conference_id=friendly_name, friendly_name=friendly_name)

    async def _conference_sid(self, friendly_name: str) -> str:
        payload = await self._request(
            "GET", f"/Conferences.json?FriendlyName={friendly_name}&Status=in-progress"
        )
        conferences = payload.get("conferences") or []
        if not conferences:
            raise TelephonyError(
                "conference_not_found",
                f"No in-progress Twilio conference named {friendly_name}",
                retryable=True,
            )
        return str(conferences[0]["sid"])

    async def join_conference(
        self, call_id: str, conference_id: str, options: ConferenceJoinOptions | None = None
    ) -> None:
        opts = options or ConferenceJoinOptions()
        attrs = [
            f'muted="{"true" if opts.muted else "false"}"',
            f'startConferenceOnEnter="{"true" if opts.start_on_enter else "false"}"',
            f'endConferenceOnExit="{"true" if opts.end_on_exit else "false"}"',
            f'beep="{"true" if opts.beep else "false"}"',
        ]
        if opts.hold_url:
            attrs.append(f'waitUrl="{_attr(opts.hold_url)}"')
            attrs.append('waitMethod="POST"')
        twiml = _twiml(f"<Dial><Conference {' '.join(attrs)}>{xml_escape(conference_id)}</Conference></Dial>")
        await self.update_call(call_id, twiml=twiml)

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
        data: dict[str, Any] = {}
        if hold is not None:
            data["Hold"] = "true" if hold else "false"
        if hold_url:
            data["HoldUrl"] = hold_url
            data["HoldMethod"] = "POST"
        if muted is not None:
            data["Mute"] = "true" if muted else "false"
        if end_conference_on_exit is not None:
            data["EndConferenceOnExit"] = "true" if end_conference_on_exit else "false"
        if not data:
            return
        sid = await self._conference_sid(conference_id)
        await self._request("POST", f"/Conferences/{sid}/Participants/{call_id}.json", data=data)

    async def leave_conference(self, conference_id: str, call_id: str) -> None:
        try:
            sid = await self._conference_sid(conference_id)
        except TelephonyError:
            return
        try:
            await self._request("DELETE", f"/Conferences/{sid}/Participants/{call_id}.json")
        except TelephonyError as exc:
            if exc.code != "provider_http_404":
                raise

    async def end_conference(self, conference_id: str, *, leg_ids: tuple[str, ...] | list[str] = ()) -> None:
        try:
            sid = await self._conference_sid(conference_id)
        except TelephonyError:
            return  # already finished
        await self._request("POST", f"/Conferences/{sid}.json", data={"Status": "completed"})

    # --- speech / media ---------------------------------------------------
    async def say(self, call_id: str, text: str, *, language: str | None = None) -> None:
        voice = settings.twilio_voice
        attrs = f' voice="{xml_escape(voice)}"' if voice else ""
        await self.update_call(call_id, twiml=_twiml(f"<Say{attrs}>{xml_escape(text)}</Say><Pause length=\"2\"/>"))

    async def start_media_stream(self, call_id: str, url: str) -> None:
        inner = f'<Start><Stream url="{_attr(url)}"/></Start><Pause length="3600"/>'
        await self.update_call(call_id, twiml=_twiml(inner))

    async def announce_and_end(self, call_id: str, text: str, *, language: str | None = None) -> None:
        voice = settings.twilio_voice
        attrs = f' voice="{xml_escape(voice)}"' if voice else ""
        await self.update_call(call_id, twiml=_twiml(f"<Say{attrs}>{xml_escape(text)}</Say><Hangup/>"))

    # --- hold / mute ------------------------------------------------------
    async def hold(self, call_id: str, *, music_url: str | None = None, conference_id: str | None = None) -> None:
        url = music_url or self.hold_music_url()
        if conference_id:
            await self.update_participant(conference_id, call_id, hold=True, hold_url=url)
            return
        # Outside a bridge, hold is implemented as a looping announcement.
        inner = "<Say>Please hold. The buyer is being connected.</Say><Pause length=\"15\"/>"
        await self.update_call(call_id, twiml=_twiml(inner))

    async def unhold(self, call_id: str, *, conference_id: str | None = None) -> None:
        if conference_id:
            await self.update_participant(conference_id, call_id, hold=False)
            return
        raise TelephonyError("conference_required", "Twilio can only unhold a conference participant")

    async def set_mute(self, call_id: str, muted: bool, *, conference_id: str | None = None) -> None:
        if not conference_id:
            raise TelephonyError("conference_required", "Twilio can only mute a conference participant")
        await self.update_participant(conference_id, call_id, muted=muted)

    # --- recording --------------------------------------------------------
    async def start_recording(self, call_id: str, *, status_callback: str | None = None) -> str:
        data: dict[str, Any] = {"RecordingChannels": "dual", "RecordingTrack": "both"}
        if status_callback:
            data["RecordingStatusCallback"] = status_callback
            data["RecordingStatusCallbackEvent"] = "completed"
        payload = await self._request("POST", f"/Calls/{call_id}/Recordings.json", data=data)
        return str(payload.get("sid", ""))

    async def stop_recording(self, call_id: str, recording_id: str) -> None:
        await self._request("POST", f"/Recordings/{recording_id}.json", data={"Status": "stopped"})

    # --- webhooks ---------------------------------------------------------
    def verify_webhook(self, *, url: str, params: dict[str, str], signature: str | None, body: bytes) -> bool:
        token = settings.twilio_auth_token
        if not signature or not token:
            return False
        payload = url + "".join(f"{key}{params[key]}" for key in sorted(params))
        digest = hmac.new(token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
        expected = base64.b64encode(digest).decode("ascii")
        return hmac.compare_digest(expected, signature)

    # --- speech -----------------------------------------------------------
    def speech_options(self, language: str) -> dict[str, Any]:
        return {
            "input": "speech",
            "language": language,
            "speechModel": settings.twilio_speech_model,
            "profanityFilter": "false",
        }

    def hold_music_url(self) -> str | None:
        return settings.twilio_hold_music_url or None


__all__ = ["TwilioTelephony"]
