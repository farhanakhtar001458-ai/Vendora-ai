"""Outbound email: Resend or Brevo HTTP APIs, SMTP fallback, or local mock.

`MOCK_EXTERNAL=true` (the default) never touches the network: it logs a
structured line and returns a deterministic-shape mock SendResult.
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
BREVO_ENDPOINT = "https://api.brevo.com/v3/smtp/email"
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


def _brevo_recipient(value: str) -> dict[str, str]:
    name, address = _parse_address(value)
    recipient = {"email": address}
    if name != "Vendora":
        recipient["name"] = name
    return recipient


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

    # Prefer HTTPS providers over SMTP. This avoids blocked outbound SMTP
    # ports on hosts such as Render's free web-service tier.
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

    if settings.brevo_api_key:
        payload = {
            "sender": {"name": sender_name, "email": sender_email},
            "to": [_brevo_recipient(to)],
            "subject": subject,
            "textContent": body_text,
        }
        if body_html:
            payload["htmlContent"] = body_html
        if cc:
            payload["cc"] = [_brevo_recipient(address) for address in cc]
        if attachments:
            payload["attachment"] = [
                {"name": name, "content": base64.b64encode(content).decode("ascii")}
                for name, content, _ in attachments
            ]
        return await _send_brevo(payload)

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

    logger.error(
        "email_not_configured: set RESEND_API_KEY, BREVO_API_KEY, or SMTP_HOST "
        "(or MOCK_EXTERNAL=true)"
    )
    return SendResult(
        ok=False,
        provider="none",
        error=(
            "Email is not configured (MOCK_EXTERNAL=false without "
            "Resend, Brevo API, or SMTP credentials)"
        ),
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
                return SendResult(ok=True, provider="resend", reference=response.json().get("id"))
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


async def _send_brevo(payload: dict[str, object]) -> SendResult:
    """Send via Brevo's transactional email REST API over HTTPS (port 443)."""
    for attempt in range(1, 4):
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                response = await client.post(
                    BREVO_ENDPOINT,
                    headers={
                        "api-key": settings.brevo_api_key,
                        "accept": "application/json",
                        "content-type": "application/json",
                    },
                    json=payload,
                )
            if response.status_code < 400:
                try:
                    reference = response.json().get("messageId")
                except (ValueError, AttributeError):
                    reference = None
                logger.info("brevo_email_accepted status=%s", response.status_code)
                return SendResult(ok=True, provider="brevo", reference=reference)
            if response.status_code in {408, 429, 500, 502, 503, 504} and attempt < 3:
                await asyncio.sleep(0.5 * 2**attempt)
                continue
            logger.warning("brevo_email_rejected status=%s", response.status_code)
            return SendResult(
                ok=False,
                provider="brevo",
                error=f"Brevo rejected the message ({response.status_code})",
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt == 3:
                logger.warning("brevo_email_network_error type=%s", type(exc).__name__)
                return SendResult(
                    ok=False,
                    provider="brevo",
                    error=f"Network error: {type(exc).__name__}",
                )
            await asyncio.sleep(0.5 * 2**attempt)
    return SendResult(ok=False, provider="brevo", error="Brevo retries exhausted")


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
        message.add_attachment(
            content, maintype=maintype, subtype=subtype or "octet-stream", filename=filename
        )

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
    if settings.brevo_api_key:
        return {"provider": "brevo", "status": "configured"}
    if settings.smtp_host:
        return {"provider": "smtp", "status": "configured"}
    return {"provider": "none", "status": "unconfigured"}


__all__ = ["SendResult", "send_email", "verify_provider"]
