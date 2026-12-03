"""Provider-facing endpoints for AI voice procurement.

These routes are called by the telephony provider, not by the browser:

* `GET|POST /telephony/{provider}/voice`  — TwiML / ExoML instructions for a leg.
* `POST /telephony/{provider}/gather`     — speech result of a `<Gather>` turn.
* `POST /telephony/twilio/hold-music`     — looping music-on-hold TwiML.
* `POST /webhooks/{provider}`             — status callbacks (signature verified, idempotent).
* `WS   /media-stream/{provider}`         — bidirectional audio stream.

Authorisation: every leg URL carries an HMAC token bound to `(call_id, role)`, so a
third party who guesses a call id cannot drive the call or join a conference. Twilio
callbacks additionally require a valid `X-Twilio-Signature`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, WebSocket
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.crypto import verify
from app.db import SessionLocal
from app.models import VoiceCall, VoiceWebhookEvent
from app.services import voice_service as voice
from app.voice.stream import handle_media_stream
from app.voice.telephony import ProviderEvent, get_telephony_provider
from app.voice.telephony.exotel import EXOTEL_EVENT_MAP

logger = logging.getLogger("vendora.voice.telephony")

router = APIRouter(prefix="/voice-procurement", tags=["voice-telephony"])

XML = "application/xml"
VALID_ROLES = {"VENDOR", "BUYER", "AI_AGENT"}


# --------------------------------------------------------------------------- #
# Markup builders
# --------------------------------------------------------------------------- #


def _twiml(body: str) -> Response:
    return Response(content=f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', media_type=XML)


def _attr(value: str) -> str:
    return xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


def _say(text: str) -> str:
    return f"<Say>{xml_escape(text)}</Say>" if text else ""


def _gather(action: str, language: str) -> str:
    return (
        f'<Gather input="speech" action="{_attr(action)}" method="POST" speechTimeout="auto" '
        f'language="{_attr(language)}" speechModel="{_attr(settings.twilio_speech_model)}"/>'
    )


def _media_stream_markup(provider_name: str, url: str) -> str:
    if provider_name == "twilio":
        return f'<Start><Stream url="{_attr(url)}"/></Start><Pause length="3600"/>'
    return f'<StartStream url="{_attr(url)}" streamType="bidirectional"/>'


# --------------------------------------------------------------------------- #
# Leg instructions
# --------------------------------------------------------------------------- #


async def _load_call_by_token(db, call_id: uuid.UUID, role: str, token: str | None) -> VoiceCall:
    if role not in VALID_ROLES or not voice.verify_leg_token(call_id, role, token):
        raise HTTPException(status_code=403, detail="Invalid call token")
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == call_id))).scalar_one_or_none()
    if call is None:
        raise HTTPException(status_code=404, detail="Call not found")
    return call


@router.api_route("/telephony/{provider_name}/voice", methods=["GET", "POST"])
async def leg_instructions(
    provider_name: str,
    call_id: uuid.UUID,
    role: str,
    request: Request,
    token: str | None = Query(default=None),
) -> Response:
    """Instructions for a freshly connected leg."""
    telephony = get_telephony_provider(provider_name)
    if telephony.name != provider_name:
        raise HTTPException(status_code=404, detail="Unknown telephony provider")
    async with SessionLocal() as db:
        call = await _load_call_by_token(db, call_id, role, token)
        if role == "AI_AGENT":
            # The service moves the AI leg onto the bridge with a REST call right after dialling.
            return _twiml('<Pause length="2"/>')
        if settings.voice_speech_mode == "media_stream":
            return _twiml(_media_stream_markup(provider_name, voice.stream_url(call_id, role)))
        if not telephony.supports_speech_turns:
            raise HTTPException(status_code=400, detail=f"{provider_name} has no speech recognition")
        turn = await voice.opening_turn(db, call, role)
        await db.commit()
    body = _say(turn.say)
    body += _gather(voice.gather_url(call_id, role), settings.voice_agent_language) if turn.gather else '<Pause length="2"/>'
    return _twiml(body)


@router.post("/telephony/{provider_name}/gather")
async def gather(
    provider_name: str,
    call_id: uuid.UUID,
    role: str,
    request: Request,
    token: str | None = Query(default=None),
) -> Response:
    """One speech turn: transcribe → conversation manager → next TwiML."""
    telephony = get_telephony_provider(provider_name)
    if telephony.name != provider_name or not telephony.supports_speech_turns:
        raise HTTPException(status_code=400, detail=f"{provider_name} does not support speech turns")
    form = await request.form()
    text = str(form.get("SpeechResult") or "").strip()
    confidence_raw = form.get("Confidence")
    try:
        confidence = float(confidence_raw) if confidence_raw not in (None, "") else None
    except (TypeError, ValueError):
        confidence = None
    action = voice.gather_url(call_id, role)
    async with SessionLocal() as db:
        call = await _load_call_by_token(db, call_id, role, token)
        if not text:
            state = dict(call.conversation_state_json or {})
            empty = int(state.get("empty_gathers") or 0) + 1
            state["empty_gathers"] = empty
            call.conversation_state_json = state
            if empty >= 3:
                await voice.finalize_call(
                    db,
                    call,
                    status=voice.VoiceCallStatus.FAILED,
                    outcome="no_speech",
                    failure_code="no_speech",
                )
                await db.commit()
                return _twiml(_say("I could not hear you. We will try again later. Goodbye.") + "<Hangup/>")
            await db.commit()
            return _twiml(_say("I did not catch that. Could you please repeat?") + _gather(action, settings.voice_agent_language))
        state = dict(call.conversation_state_json or {})
        state["empty_gathers"] = 0
        call.conversation_state_json = state
        turn = await voice.handle_speech(
            db, call=call, role=role, text=text, confidence=confidence, source="PROVIDER_STT"
        )
        await db.commit()
        ended = call.status in voice.TERMINAL_STATUSES
    body = _say(turn.say)
    if ended or turn.end_call:
        body += "<Hangup/>"
    elif turn.gather:
        body += _gather(action, settings.voice_agent_language)
    else:
        # The service performs the provider action (hold, bridge, hang up) over REST.
        body += '<Pause length="5"/>'
    return _twiml(body)


@router.api_route("/telephony/twilio/hold-music", methods=["GET", "POST"])
async def hold_music(token: str | None = Query(default=None)) -> Response:
    """Looping music-on-hold TwiML used when no hold-music file is configured."""
    if not verify("hold-music", token):
        raise HTTPException(status_code=403, detail="Invalid hold music token")
    return _twiml(
        "<Say>Please hold. The buyer is being connected. Your call is not disconnected.</Say>"
        '<Pause length="10"/><Redirect method="POST">'
        f"{_attr(settings.voice_public_url(voice.API + '/telephony/twilio/hold-music?token=' + str(token)))}"
        "</Redirect>"
    )


# --------------------------------------------------------------------------- #
# Webhooks
# --------------------------------------------------------------------------- #


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, default=str)


def _event_id(provider_name: str, payload: dict[str, Any]) -> str:
    leg = payload.get("CallSid") or payload.get("leg_sid") or payload.get("LegSID") or payload.get("leg_id") or ""
    key = payload.get("SequenceNumber") or payload.get("Timestamp") or payload.get("event_id")
    digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:24]
    return f"{leg}:{key or digest}"


def _twilio_event(payload: dict[str, Any]) -> ProviderEvent | None:
    if payload.get("RecordingSid") and str(payload.get("RecordingStatus", "")).lower() == "completed":
        return ProviderEvent(
            type="recording.available",
            leg_id=payload.get("CallSid"),
            raw={"recording_url": payload.get("RecordingUrl"), "recording_sid": payload.get("RecordingSid")},
        )
    status = str(payload.get("CallStatus") or "").lower()
    mapping = {
        "queued": "call.initiated",
        "ringing": "call.ringing",
        "in-progress": "call.answered",
        "completed": "call.completed",
    }
    event_type = mapping.get(status)
    if event_type is None:
        if status in {"busy", "failed", "no-answer", "canceled", "cancelled"}:
            event_type = "call.failed"
        else:
            return None
    return ProviderEvent(
        type=event_type,
        leg_id=payload.get("CallSid"),
        status=status,
        reason=status if event_type == "call.failed" else None,
        raw=payload,
    )


def _exotel_event(payload: dict[str, Any]) -> ProviderEvent:
    name = str(payload.get("event") or payload.get("event_type") or payload.get("status") or "unknown").lower()
    leg = payload.get("leg_sid") or payload.get("LegSID") or payload.get("CallSid") or payload.get("call_sid")
    return ProviderEvent(
        type=EXOTEL_EVENT_MAP.get(name, f"exotel.{name}"),
        leg_id=str(leg) if leg else None,
        status=name,
        reason=str(payload.get("reason") or payload.get("hangup_cause_code") or "") or None,
        raw=payload,
    )


def _mock_event(payload: dict[str, Any]) -> ProviderEvent:
    confidence = payload.get("confidence")
    return ProviderEvent(
        type=str(payload.get("event") or payload.get("type") or "unknown"),
        leg_id=payload.get("leg_id"),
        role=payload.get("role"),
        status=payload.get("status"),
        text=payload.get("text"),
        confidence=float(confidence) if confidence is not None else None,
        reason=payload.get("reason"),
        raw=payload,
    )


def normalise_event(provider_name: str, payload: dict[str, Any]) -> ProviderEvent | None:
    if provider_name == "twilio":
        return _twilio_event(payload)
    if provider_name == "exotel":
        return _exotel_event(payload)
    return _mock_event(payload)


def _signature_valid(provider_name: str, *, url: str, params: dict[str, str], signature: str | None, body: bytes) -> bool:
    telephony = get_telephony_provider(provider_name)
    if provider_name == "twilio" and not settings.mock_external:
        return telephony.verify_webhook(url=url, params=params, signature=signature, body=body)
    if signature is not None:
        return telephony.verify_webhook(url=url, params=params, signature=signature, body=body)
    return True  # per-call URL token already verified; providers without signatures rely on it


async def _process_webhook(event_id: uuid.UUID) -> None:
    """Background processing of one verified webhook (own session, own transaction)."""
    async with SessionLocal() as db:
        row = (await db.execute(select(VoiceWebhookEvent).where(VoiceWebhookEvent.id == event_id))).scalar_one_or_none()
        if row is None or row.status == "PROCESSED":
            return
        try:
            event = normalise_event(row.provider, row.payload_json or {})
            if event is None:
                row.status = "IGNORED"
            else:
                call = await voice.handle_provider_event(db, event)
                row.call_id = call.id if call else None
                row.status = "PROCESSED"
            row.processed_at = voice.utcnow()
            await db.commit()
        except Exception as exc:  # noqa: BLE001 - a webhook failure must not retry forever
            logger.exception("voice_webhook_processing_failed event_id=%s", event_id)
            row.status = "FAILED"
            row.error = f"{type(exc).__name__}: {exc}"[:500]
            await db.commit()


@router.post("/webhooks/{provider_name}")
async def provider_webhook(
    provider_name: str,
    request: Request,
    background_tasks: BackgroundTasks,
    call_id: uuid.UUID | None = Query(default=None),
    token: str | None = Query(default=None),
) -> dict[str, Any]:
    """Status callback. Verifies, de-duplicates, acknowledges fast, processes in background."""
    telephony = get_telephony_provider(provider_name)
    if telephony.name != provider_name:
        raise HTTPException(status_code=404, detail="Unknown telephony provider")
    body = await request.body()
    content_type = request.headers.get("content-type", "")
    params: dict[str, str] = {}
    if "form" in content_type:
        form = await request.form()
        params = {key: str(value) for key, value in form.items()}
        payload: dict[str, Any] = dict(params)
    else:
        try:
            decoded = json.loads(body or b"{}")
        except ValueError:
            raise HTTPException(status_code=400, detail="Webhook body must be JSON or form-encoded") from None
        payload = decoded if isinstance(decoded, dict) else {"data": decoded}

    token_valid = call_id is not None and voice.verify_webhook_token(call_id, token)
    url = settings.voice_public_url(request.url.path) + (f"?{request.url.query}" if request.url.query else "")
    signature = request.headers.get("x-twilio-signature") or request.headers.get("x-vendora-voice-signature")
    if not (token_valid and _signature_valid(provider_name, url=url, params=params, signature=signature, body=body)):
        logger.warning("voice_webhook_rejected provider=%s call_id=%s", provider_name, call_id)
        raise HTTPException(status_code=403, detail="Webhook signature verification failed")

    async with SessionLocal() as db:
        row = VoiceWebhookEvent(
            org_id=None,
            provider=provider_name,
            provider_event_id=_event_id(provider_name, payload)[:160],
            event_type=str(payload.get("CallStatus") or payload.get("event") or payload.get("event_type") or "")[:80] or None,
            call_id=call_id,
            signature_valid=True,
            payload_json=payload,
            status="RECEIVED",
        )
        db.add(row)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            return {"received": True, "duplicate": True}
        event_row_id = row.id
    background_tasks.add_task(_process_webhook, event_row_id)
    return {"received": True, "duplicate": False}


# --------------------------------------------------------------------------- #
# Media stream
# --------------------------------------------------------------------------- #


@router.websocket("/media-stream/{provider_name}")
async def media_stream(
    websocket: WebSocket,
    provider_name: str,
    call_id: uuid.UUID,
    role: str,
    token: str | None = Query(default=None),
) -> None:
    await handle_media_stream(websocket, provider_name=provider_name, call_id=call_id, role=role, token=token)


__all__ = ["normalise_event", "router"]
