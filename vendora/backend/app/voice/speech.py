"""Speech adapters and audio helpers for the media-stream transport.

Used only when ``VOICE_SPEECH_MODE=media_stream`` (Exotel AgentStream, or Twilio Media
Streams). Providers that do their own speech recognition and TTS (Twilio `<Gather>` +
`<Say>`) never touch this module.

Audio conventions:

* Internal format is signed 16-bit little-endian mono PCM (the AgentStream format).
* Twilio Media Streams carry base64 μ-law at 8 kHz; :func:`mulaw_to_pcm16` converts it.
* OpenAI TTS returns 24 kHz PCM; :func:`resample_pcm16` brings it to the stream rate.
"""

from __future__ import annotations

import array
import io
import logging
import math
import wave
from typing import Protocol

import httpx

from app.config import settings

logger = logging.getLogger("vendora.voice.speech")

FRAME_MS = 20
SILENCE_RMS = 320.0


class SpeechError(RuntimeError):
    """Speech provider failure (retryable by the caller)."""


class SpeechToText(Protocol):
    async def transcribe(self, audio: bytes, *, sample_rate: int, language: str) -> str: ...


class TextToSpeech(Protocol):
    async def synthesize(self, text: str, *, language: str, sample_rate: int) -> bytes: ...


# --------------------------------------------------------------------------- #
# Audio helpers
# --------------------------------------------------------------------------- #


def _build_mulaw_table() -> list[int]:
    table: list[int] = []
    for byte in range(256):
        value = ~byte & 0xFF
        sign = value & 0x80
        exponent = (value >> 4) & 0x07
        mantissa = value & 0x0F
        sample = ((mantissa << 3) + 0x84) << exponent
        sample -= 0x84
        table.append(-sample if sign else sample)
    return table


_MULAW_DECODE = _build_mulaw_table()


def mulaw_to_pcm16(data: bytes) -> bytes:
    """Decode μ-law bytes to signed 16-bit little-endian PCM."""
    out = bytearray(len(data) * 2)
    for index, byte in enumerate(data):
        sample = _MULAW_DECODE[byte]
        out[2 * index] = sample & 0xFF
        out[2 * index + 1] = (sample >> 8) & 0xFF
    return bytes(out)


def pcm16_to_mulaw(data: bytes) -> bytes:
    """Encode signed 16-bit little-endian PCM as μ-law."""
    samples = array.array("h")
    samples.frombytes(data[: len(data) - (len(data) % 2)])
    out = bytearray(len(samples))
    bias = 0x84
    for index, sample in enumerate(samples):
        sign = 0x80 if sample < 0 else 0x00
        value = min(abs(sample), 32635) + bias
        exponent = int(math.log2(value)) - 7
        exponent = max(0, min(exponent, 7))
        mantissa = (value >> (exponent + 3)) & 0x0F
        out[index] = (~(sign | (exponent << 4) | mantissa)) & 0xFF
    return bytes(out)


def resample_pcm16(data: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linear-interpolation resampler for 16-bit mono PCM."""
    if src_rate == dst_rate or not data:
        return data
    samples = array.array("h")
    samples.frombytes(data[: len(data) - (len(data) % 2)])
    if not samples:
        return b""
    ratio = src_rate / dst_rate
    out_len = max(1, int(len(samples) / ratio))
    out = array.array("h", [0] * out_len)
    for index in range(out_len):
        position = index * ratio
        left = int(position)
        right = min(left + 1, len(samples) - 1)
        fraction = position - left
        out[index] = int(samples[left] * (1 - fraction) + samples[right] * fraction)
    return out.tobytes()


def rms(pcm: bytes) -> float:
    """Root-mean-square amplitude of a 16-bit PCM frame."""
    if len(pcm) < 2:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if not samples:
        return 0.0
    return math.sqrt(sum(sample * sample for sample in samples) / len(samples))


def pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm)
    return buffer.getvalue()


def split_frames(pcm: bytes, sample_rate: int) -> list[bytes]:
    """Split PCM into 20 ms frames (the AgentStream frame size)."""
    size = int(sample_rate * FRAME_MS / 1000) * 2
    return [pcm[index : index + size] for index in range(0, len(pcm) - size + 1, size)]


class VoiceActivityDetector:
    """Energy-based end-of-utterance detector (no model, no external service)."""

    def __init__(self, *, threshold: float = SILENCE_RMS, silence_ms: int = 700, max_ms: int = 15000) -> None:
        self.threshold = threshold
        self.silence_ms = silence_ms
        self.max_ms = max_ms
        self.reset()

    def reset(self) -> None:
        self._speech_ms = 0
        self._silence_ms = 0
        self._started = False

    def feed(self, frame: bytes) -> bool:
        """Feed one 20 ms frame; returns True when the utterance is complete."""
        level = rms(frame)
        if level >= self.threshold:
            self._started = True
            self._speech_ms += FRAME_MS
            self._silence_ms = 0
        elif self._started:
            self._silence_ms += FRAME_MS
        if self._speech_ms + self._silence_ms >= self.max_ms:
            return True
        return self._started and self._silence_ms >= self.silence_ms

    @property
    def started(self) -> bool:
        return self._started


# --------------------------------------------------------------------------- #
# Providers
# --------------------------------------------------------------------------- #


def _iso_language(language: str) -> str:
    return "hi" if language.startswith("hi") or language == "hinglish" else "en"


class OpenAISpeech:
    """OpenAI Whisper (STT) and TTS. Requires ``OPENAI_API_KEY``."""

    def __init__(self) -> None:
        self._timeout = httpx.Timeout(30.0, connect=10.0)

    def _headers(self) -> dict[str, str]:
        if not settings.openai_api_key:
            raise SpeechError("OPENAI_API_KEY is not configured for voice speech services")
        return {"Authorization": f"Bearer {settings.openai_api_key}"}

    async def transcribe(self, audio: bytes, *, sample_rate: int, language: str) -> str:
        if not audio:
            return ""
        try:
            async with httpx.AsyncClient(timeout=self._timeout, headers=self._headers()) as client:
                response = await client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    data={"model": settings.voice_stt_model, "language": _iso_language(language), "response_format": "json"},
                    files={"file": ("utterance.wav", pcm_to_wav(audio, sample_rate), "audio/wav")},
                )
            response.raise_for_status()
            return str(response.json().get("text", "")).strip()
        except httpx.HTTPError as exc:
            raise SpeechError(f"Speech recognition failed: {exc}") from exc

    async def synthesize(self, text: str, *, language: str, sample_rate: int) -> bytes:
        if not text.strip():
            return b""
        try:
            async with httpx.AsyncClient(timeout=self._timeout, headers=self._headers()) as client:
                response = await client.post(
                    "https://api.openai.com/v1/audio/speech",
                    json={
                        "model": settings.voice_tts_model,
                        "voice": settings.voice_tts_voice,
                        "input": text[:4000],
                        "response_format": "pcm",  # 24 kHz, 16-bit, mono
                    },
                )
            response.raise_for_status()
            return resample_pcm16(response.content, 24000, sample_rate)
        except httpx.HTTPError as exc:
            raise SpeechError(f"Speech synthesis failed: {exc}") from exc


class MockSpeech:
    """Deterministic stand-in: no network, no audio. Used by tests and local runs."""

    async def transcribe(self, audio: bytes, *, sample_rate: int, language: str) -> str:
        return ""

    async def synthesize(self, text: str, *, language: str, sample_rate: int) -> bytes:
        frames = max(1, min(len(text) // 10, 60))
        return b"\x00\x00" * int(sample_rate * FRAME_MS / 1000) * frames


_stt: SpeechToText | None = None
_tts: TextToSpeech | None = None


def get_stt() -> SpeechToText:
    global _stt
    if _stt is None:
        _stt = MockSpeech() if settings.voice_stt_provider == "mock" else OpenAISpeech()
    return _stt


def get_tts() -> TextToSpeech:
    global _tts
    if _tts is None:
        _tts = MockSpeech() if settings.voice_tts_provider in {"mock", "provider"} else OpenAISpeech()
    return _tts


def set_speech_providers(stt: SpeechToText | None, tts: TextToSpeech | None) -> None:
    """Inject fakes (tests). Pass ``None`` to restore the configured providers."""
    global _stt, _tts
    _stt, _tts = stt, tts


__all__ = [
    "FRAME_MS",
    "MockSpeech",
    "OpenAISpeech",
    "SpeechError",
    "SpeechToText",
    "TextToSpeech",
    "VoiceActivityDetector",
    "get_stt",
    "get_tts",
    "mulaw_to_pcm16",
    "pcm16_to_mulaw",
    "pcm_to_wav",
    "resample_pcm16",
    "rms",
    "set_speech_providers",
    "split_frames",
]
