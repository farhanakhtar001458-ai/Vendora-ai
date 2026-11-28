"""Outbound email: Resend HTTP API, SMTP, or a deterministic local mock.

`MOCK_EXTERNAL=true` (the default) never touches the network: it logs a
structured line and returns `SendResult(ok=True, mock=True, reference="MOCK-..." )`
so dispatch flows can be exercised offline.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import smtplib
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import httpx

from app.config import settings

logger = logging.getLogger("vendora.email")

RESEND_ENDPOINT = "https://api.resend.com/emails"
_TIMEOUT = httpx.Timeout(15.0, connect=5.0)


@dataclass(slots=True)
class SendResult:
    ok: bool
    provider: str
    reference: str | None = None
    error: str | None = None
    mock: bool = False


def _split_from(value: str) -> tuple[str, str]:
    if "<" in value and value.endswith(">"):
        name, _, address = value.partition("<")
        return name.strip().strip('"') or "Vendora", address.rstrip(">").strip()
    return "Vendora", value.strip()


def _mock_reference(prefix: str) -> str:
    return f"MOCK-{prefix}-{uuid.uuid4().hex[:10].upper()}"


def _parse_address(value: str) -> tuple[str, str]:
    """Split `Name <addr>` or bare `addr` into `(name, email)`."""
    return _split_from(value)


async def send_email(
    *,
    to: str,
    subject: str,
    body_text: str,
    body_html: str | None = None,
    attachments: list[tuple[str, bytes, str]] | None = None,
    cc: list[str] | None = None,
) -> SendResult:
    """Send (or mock) one transactional email. Never raises for provider errors."""
    if not to or "@" not in to:
        return SendResult(ok=False, provider="none", error="Recipient email is invalid")

    if settings.mock_external:
        reference = _mock_reference("EMAIL")
        logger.info(
            "email_mock to=%s subject=%r attachments=%s reference=%s",
            to,
            subject[:120],
            [name for name, _, _ in (attachments or [])],
            reference,
        )
        return SendResult(ok=True, provider="mock", reference=reference, mock=True)

    sender_name, sender_email = _parse_address(settings.email_from)

    if settings.resend_api_key:
        payload: dict[str, object] = {
            "from": formataddr((sender_name, sender_email)),
            "to": [to],
            "subject": subject,
            "text": body_text,
        }
        if body_html:
            payload["html"] = body_html
        if cc:
            payload["cc"] = cc
        if attachments:
            payload["attachments"] = [
                {"filename": name, "content": base64.b64encode(content).decode("ascii")}
                for name, content, _ in attachments
            ]
        return await _send_resend(payload)

    if settings.smtp_host:
        return await asyncio.to_thread(
            _send_smtp,
            to=to,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            attachments=attachments or [],
            sender=(sender_name, sender_email),
            cc=cc or [],
        )

    logger.error("email_not_configured: set RESEND_API_KEY or SMTP_HOST (or MOCK_EXTERNAL=true)")
    return SendResult(
        ok=False,
        provider="none",
        error="Email is not configured (MOCK_EXTERNAL=false without Resend/SMTP credentials)",
    )


async def _send_resend(payload: dict[str, object]) -> SendResult:
    for attempt in range(1, 4):
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                response = await client.post(
                    RESEND_ENDPOINT,
                    headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                    json=payload,
                )
            if response.status_code < 400:
                return SendResult(
                    ok=True, provider="resend", reference=response.json().get("id")
                )
            if response.status_code in {429, 500, 502, 503, 504} and attempt < 3:
                await asyncio.sleep(0.5 * 2**attempt)
                continue
            return SendResult(
                ok=False,
                provider="resend",
                error=f"Resend rejected the message ({response.status_code})",
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt == 3:
                return SendResult(ok=False, provider="resend", error=f"Network error: {exc}")
            await asyncio.sleep(0.5 * 2**attempt)
    return SendResult(ok=False, provider="resend", error="Resend retries exhausted")


def _send_smtp(
    *,
    to: str,
    subject: str,
    body_text: str,
    body_html: str | None,
    attachments: list[tuple[str, bytes, str]],
    sender: tuple[str, str],
    cc: list[str],
) -> SendResult:
    name, address = sender
    message = EmailMessage()
    message["From"] = formataddr((name, address))
    message["To"] = to
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain=address.split("@")[-1] or "vendora.local")
    message.set_content(body_text)
    if body_html:
        message.add_alternative(body_html, subtype="html")
    for filename, content, mime in attachments:
        maintype, _, subtype = (mime or "application/octet-stream").partition("/")
        message.add_attachment(content, maintype=maintype, subtype=subtype or "octet-stream",
                               filename=filename)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return SendResult(ok=True, provider="smtp", reference=message["Message-ID"])
    except Exception as exc:
        logger.exception("smtp_send_failed")
        return SendResult(ok=False, provider="smtp", error=str(exc)[:300])


async def verify_provider() -> dict[str, str]:
    """Non-destructive provider summary for health/meta endpoints."""
    if settings.mock_external:
        return {"provider": "mock", "status": "ok"}
    if settings.resend_api_key:
        return {"provider": "resend", "status": "configured"}
    if settings.smtp_host:
        return {"provider": "smtp", "status": "configured"}
    return {"provider": "none", "status": "unconfigured"}


__all__ = ["SendResult", "send_email", "verify_provider"]
