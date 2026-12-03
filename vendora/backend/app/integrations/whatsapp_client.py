"""Meta WhatsApp Cloud API client with signature verification and mock mode."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
import uuid

import httpx

from app.config import settings
from app.integrations.email_client import SendResult

logger = logging.getLogger("vendora.whatsapp")

_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_DIGITS = re.compile(r"\D+")


def normalise_phone(number: str, *, default_country_code: str = "91") -> str:
    """Normalise to E.164 digits: `+919820011001` -> `919820011001`."""
    if not number:
        return ""
    digits = _DIGITS.sub("", str(number))
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10:
        digits = f"{default_country_code}{digits}"
    elif len(digits) == 11 and digits.startswith("0"):
        digits = f"{default_country_code}{digits[1:]}"
    return digits


def _endpoint() -> str:
    return (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )


def _mock_reference() -> str:
    return f"MOCK-WA-{uuid.uuid4().hex[:10].upper()}"


def verify_webhook_signature(raw_body: bytes, header_value: str | None) -> bool:
    """Validate `X-Hub-Signature-256: sha256=<hex>` with constant-time compare."""
    # Never bypass webhook authentication: Meta signatures are checked even
    # when outbound integrations are in mock mode.
    if not settings.whatsapp_webhook_secret or not header_value:
        return False
    expected = (
        "sha256=" + hmac.new(settings.whatsapp_webhook_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    )
    return hmac.compare_digest(expected, header_value.strip())


def verify_challenge(mode: str | None, token: str | None, challenge: str | None) -> str | None:
    """Meta GET verification handshake: echo the challenge when the token matches."""
    if mode == "subscribe" and token and hmac.compare_digest(token, settings.whatsapp_verify_token):
        return challenge or ""
    return None


async def send_whatsapp(*, to: str, body_text: str) -> SendResult:
    """Send a WhatsApp text message (or mock it when MOCK_EXTERNAL=true)."""
    phone = normalise_phone(to)
    if not phone or len(phone) < 8:
        return SendResult(ok=False, provider="whatsapp", error="Invalid WhatsApp number")

    if settings.mock_external:
        reference = _mock_reference()
        logger.info("whatsapp_mock to=%s chars=%s reference=%s", phone, len(body_text), reference)
        return SendResult(ok=True, provider="mock", reference=reference, mock=True)

    if not settings.whatsapp_token or not settings.whatsapp_phone_number_id:
        return SendResult(
            ok=False,
            provider="whatsapp",
            error="WhatsApp is not configured (WHATSAPP_ACCESS_TOKEN / WHATSAPP_PHONE_NUMBER_ID)",
        )

    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": phone,
        "type": "text",
        "text": {"preview_url": False, "body": body_text[:4096]},
    }
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_token}",
        "Content-Type": "application/json",
    }

    for attempt in range(1, 4):
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                response = await client.post(_endpoint(), headers=headers, json=payload)
            if response.status_code < 400:
                try:
                    message_id = response.json()["messages"][0]["id"]
                except (KeyError, IndexError, ValueError):  # pragma: no cover - defensive
                    message_id = None
                return SendResult(ok=True, provider="whatsapp", reference=message_id)
            if response.status_code in {429, 500, 502, 503, 504} and attempt < 3:
                await asyncio.sleep(0.5 * 2**attempt)
                continue
            return SendResult(
                ok=False,
                provider="whatsapp",
                error=f"Meta API rejected the message ({response.status_code}): {response.text[:180]}",
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt == 3:
                return SendResult(ok=False, provider="whatsapp", error=f"Network error: {exc}")
            await asyncio.sleep(0.5 * 2**attempt)
    return SendResult(ok=False, provider="whatsapp", error="WhatsApp retries exhausted")


async def mark_read(message_id: str) -> bool:  # pragma: no cover - provider dependent
    """Best-effort read receipt for inbound messages."""
    if settings.mock_external or not settings.whatsapp_token:
        return True
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            response = await client.post(
                _endpoint(),
                headers={"Authorization": f"Bearer {settings.whatsapp_token}"},
                json={"messaging_product": "whatsapp", "status": "read", "message_id": message_id},
            )
        return response.status_code < 400
    except httpx.HTTPError:
        return False


__all__ = [
    "mark_read",
    "normalise_phone",
    "send_whatsapp",
    "verify_challenge",
    "verify_webhook_signature",
]
