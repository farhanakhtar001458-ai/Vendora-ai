"""WebSocket media-stream handler (Exotel AgentStream / Twilio Media Streams).

Turn-based core, streaming transport: audio from the far end is buffered, an
energy-based detector finds the end of each utterance, STT turns it into text, the
conversation manager produces the next line, and TTS audio is streamed back in 20 ms
frames. The conversation logic itself lives in `app.services.voice_service`.

Half-duplex by design: audio received while the agent is speaking is ignored, which
prevents the agent's own voice (echo) from triggering a barge-in loop.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import uuid

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import VoiceCall
from app.services import voice_service as voice
from app.voice.speech import (
    VoiceActivityDetector,
    get_stt,
    get_tts,
    mulaw_to_pcm16,
    pcm16_to_mulaw,
    split_frames,
)
from app.voice.telephony import get_telephony_provider

logger = logging.getLogger("vendora.voice.stream")

FRAME_SECONDS = 0.02
#: After these actions the leg is redirected or hung up by the service, so the socket closes.
TERMINAL_ACTIONS = {"HOLD", "JOIN_CONFERENCE", "RELEASE_VENDOR", "END"}


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


async def handle_media_stream(
    websocket: WebSocket,
    *,
    provider_name: str,
    call_id: uuid.UUID,
    role: str,
    token: str | None,
) -> None:
    if not voice.verify_leg_token(call_id, role, token):
        await websocket.close(code=4401)
        return
    telephony = get_telephony_provider(provider_name)
    if not telephony.supports_media_stream:
        await websocket.close(code=4404)
        return
    is_mulaw = provider_name == "twilio"

    async with SessionLocal() as db:
        call = (await db.execute(select(VoiceCall).where(VoiceCall.id == call_id))).scalar_one_or_none()
        if call is None:
            await websocket.close(code=4404)
            return
        language = settings.voice_agent_language

    await websocket.accept()
    stt, tts = get_stt(), get_tts()
    vad = VoiceActivityDetector()
    buffer = bytearray()
    stream_sid: str | None = None
    sample_rate = 8000
    speaking = False
    logger.info("voice_stream_open call_id=%s role=%s provider=%s", call_id, role, provider_name)

    async def speak(text: str) -> None:
        nonlocal speaking
        if not text.strip():
            return
        audio = await tts.synthesize(text, language=language, sample_rate=sample_rate)
        speaking = True
        try:
            for frame in split_frames(audio, sample_rate):
                payload = pcm16_to_mulaw(frame) if is_mulaw else frame
                await websocket.send_text(
                    json.dumps({"event": "media", "stream_sid": stream_sid, "media": {"payload": _b64(payload)}})
                )
                await asyncio.sleep(FRAME_SECONDS)
            await websocket.send_text(json.dumps({"event": "mark", "stream_sid": stream_sid, "mark": {"name": "turn-end"}}))
        finally:
            speaking = False

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except ValueError:
                logger.warning("voice_stream_bad_frame call_id=%s", call_id)
                continue
            event = message.get("event")
            if event == "start":
                start = message.get("start") or {}
                stream_sid = start.get("stream_sid") or message.get("stream_sid")
                media_format = start.get("media_format") or {}
                try:
                    sample_rate = int(media_format.get("sample_rate") or 8000)
                except (TypeError, ValueError):
                    sample_rate = 8000
                logger.info("voice_stream_start call_id=%s stream_sid=%s rate=%s", call_id, stream_sid, sample_rate)
            elif event == "media":
                if speaking:
                    continue  # half-duplex: ignore echo while the agent talks
                media = message.get("media") or {}
                try:
                    payload = base64.b64decode(media.get("payload", ""))
                except (ValueError, TypeError):
                    continue
                pcm = mulaw_to_pcm16(payload) if is_mulaw else payload
                if not vad.feed(pcm):
                    buffer.extend(pcm)
                    continue
                audio = bytes(buffer)
                buffer.clear()
                vad.reset()
                try:
                    text = await stt.transcribe(audio, sample_rate=sample_rate, language=language)
                except Exception:  # noqa: BLE001 - a failed transcription must not kill the stream
                    logger.exception("voice_stream_stt_failed call_id=%s", call_id)
                    continue
                if not text.strip():
                    continue
                async with SessionLocal() as db:
                    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == call_id))).scalar_one_or_none()
                    if call is None:
                        break
                    turn = await voice.handle_speech(
                        db, call=call, role=role, text=text, source="VOICE_STT"
                    )
                    await db.commit()
                await speak(turn.say)
                if turn.action in TERMINAL_ACTIONS:
                    logger.info("voice_stream_closing call_id=%s action=%s", call_id, turn.action)
                    break
            elif event == "stop":
                logger.info("voice_stream_stop call_id=%s reason=%s", call_id, (message.get("stop") or {}).get("reason"))
                break
            elif event in {"dtmf", "mark", "connected"}:
                continue
    except WebSocketDisconnect:
        logger.info("voice_stream_disconnected call_id=%s", call_id)
    except Exception:  # noqa: BLE001 - never leave a socket half-open
        logger.exception("voice_stream_failed call_id=%s", call_id)
    finally:
        try:
            await websocket.close()
        except RuntimeError:
            pass


__all__ = ["handle_media_stream"]
