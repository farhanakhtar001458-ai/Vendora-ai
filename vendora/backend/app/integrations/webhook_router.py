"""Verified inbound webhooks: Meta WhatsApp Cloud API and inbound email.

Security:
* `X-Hub-Signature-256` (sha256 HMAC of the raw body) for WhatsApp,
* `X-Vendora-Signature` (same scheme, `INBOUND_EMAIL_SECRET`) for email,
* verification is skipped **only** when `MOCK_EXTERNAL=true`.

Matching: RFQ code appears in the subject/body first, then the vendor is matched
by email address or normalised WhatsApp number inside the tenant. Unmatched
traffic returns `202 {"matched": false}` and writes nothing.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import re
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Header, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import func, select

from app.config import settings
from app.db import SessionLocal
from app.enums import DispatchChannel, DispatchStatus, RfqStatus
from app.integrations.whatsapp_client import normalise_phone, verify_challenge, verify_webhook_signature
from app.models import Organization, Quote, Rfq, RfqVendor, Vendor

logger = logging.getLogger("vendora.webhooks")

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

_RFQ_CODE_RE = re.compile(r"(VND-RFQ-\d{4}-\d{4})", re.IGNORECASE)


def _envelope(status: int, detail: str, code: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail, "code": code, "fields": None})


def verify_email_signature(raw_body: bytes, header_value: str | None) -> bool:
    if settings.mock_external:
        return True
    if not header_value:
        return False
    expected = (
        "sha256=" + hmac.new(settings.inbound_email_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    )
    provided = header_value.strip()
    return hmac.compare_digest(expected, provided if provided.startswith("sha256=") else f"sha256={provided}")


async def _read_payload(request: Request) -> tuple[dict[str, Any], bytes]:
    """Accept JSON, form-encoded, or multipart payloads from email providers."""
    raw = await request.body()
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type:
        try:
            return json.loads(raw or b"{}"), raw
        except json.JSONDecodeError:
            return {}, raw

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        payload: dict[str, Any] = {key: value for key, value in form.items() if isinstance(value, str)}
        attachments: list[dict[str, Any]] = []
        for _field, value in form.multi_items():
            filename = getattr(value, "filename", None)
            if filename:
                content = await value.read()
                attachments.append(
                    {
                        "filename": filename,
                        "mime_type": getattr(value, "content_type", None),
                        "content_base64": base64.b64encode(content).decode("ascii"),
                    }
                )
        payload["attachments"] = attachments
        return payload, raw

    try:
        return json.loads(raw or b"{}"), raw
    except json.JSONDecodeError:
        return {}, raw


def _normalise_email_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Map common inbound-email providers onto the canonical shape."""
    sender = (
        payload.get("from")
        or payload.get("sender")
        or payload.get("From")
        or (payload.get("envelope") or {}).get("from")
    )
    if isinstance(sender, dict):  # some providers send {"email": ..., "name": ...}
        sender = sender.get("email") or sender.get("address")
    if isinstance(sender, list):
        sender = sender[0] if sender else None

    subject = payload.get("subject") or payload.get("Subject") or ""
    text = (
        payload.get("text")
        or payload.get("plain")
        or payload.get("body")
        or payload.get("stripped-text")
        or ""
    )
    if not text and isinstance(payload.get("html"), str):
        text = re.sub(r"<[^>]+>", " ", payload["html"])

    attachments = payload.get("attachments") or []
    normalised_attachments: list[dict[str, Any]] = []
    for attachment in attachments if isinstance(attachments, list) else []:
        if not isinstance(attachment, dict):
            continue
        content_b64 = (
            attachment.get("content_base64") or attachment.get("content") or attachment.get("data") or ""
        )
        normalised_attachments.append(
            {
                "filename": attachment.get("filename") or attachment.get("name") or "attachment",
                "mime_type": attachment.get("mime_type") or attachment.get("content_type"),
                "content_base64": content_b64,
            }
        )

    return {
        "from": str(sender or "").strip(),
        "subject": str(subject or ""),
        "text": str(text or ""),
        "attachments": normalised_attachments,
        "rfq_code": payload.get("rfq_code"),
    }


def _normalise_whatsapp_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Support both the canonical shape and the native Meta Cloud API shape."""
    if payload.get("entry"):
        messages: list[dict[str, Any]] = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for message in value.get("messages", []) or []:
                    text = (
                        (message.get("text") or {}).get("body")
                        or (message.get("button") or {}).get("text")
                        or (message.get("interactive") or {}).get("button_reply", {}).get("title")
                        or ""
                    )
                    attachments: list[dict[str, Any]] = []
                    document = message.get("document") or message.get("image") or {}
                    if document:
                        attachments.append(
                            {
                                "filename": document.get("filename") or "whatsapp-file",
                                "mime_type": document.get("mime_type"),
                                "media_id": document.get("id"),
                                "content_base64": "",
                            }
                        )
                    messages.append(
                        {
                            "from": message.get("from", ""),
                            "text": text,
                            "attachments": attachments,
                            "message_id": message.get("id"),
                        }
                    )
        first = messages[0] if messages else {"from": "", "text": "", "attachments": []}
        return {
            "from": first["from"],
            "subject": "",
            "text": first["text"],
            "attachments": first["attachments"],
            "rfq_code": None,
            "batch": messages,
        }

    return {
        "from": str(payload.get("from") or payload.get("wa_id") or "").strip(),
        "subject": str(payload.get("subject") or ""),
        "text": str(payload.get("text") or ""),
        "attachments": payload.get("attachments") or [],
        "rfq_code": payload.get("rfq_code"),
    }


async def _match_and_ingest(
    *,
    channel: DispatchChannel,
    payload: dict[str, Any],
    org_hint: str | None = None,
) -> dict[str, Any]:
    """Match an inbound message to an RFQ + vendor and ingest it as a quote."""
    combined = f"{payload.get('subject') or ''}\n{payload.get('text') or ''}"
    match = _RFQ_CODE_RE.search(combined)
    rfq_code = payload.get("rfq_code") or (match.group(1).upper() if match else None)
    sender_email = (payload.get("from") or "").lower().strip()
    sender_phone = normalise_phone(payload.get("from") or "")
    org_uuid: uuid.UUID | None = None
    if org_hint:
        try:
            org_uuid = uuid.UUID(str(org_hint))
        except ValueError:
            return {"matched": False, "reason": "Invalid org_id hint"}

    closed_statuses = {RfqStatus.CANCELLED, RfqStatus.CLOSED, RfqStatus.PO_ISSUED}

    async with SessionLocal() as db:
        rfq: Rfq | None = None
        if rfq_code:
            stmt = select(Rfq).where(func.upper(Rfq.rfq_code) == rfq_code.upper())
            if org_uuid is not None:
                stmt = stmt.where(Rfq.org_id == org_uuid)
            rfq = (await db.execute(stmt)).scalars().first()
        if rfq is None and sender_email and "@" in sender_email:
            stmt = (
                select(Rfq)
                .join(RfqVendor, RfqVendor.rfq_id == Rfq.id)
                .join(Vendor, Vendor.id == RfqVendor.vendor_id)
                .where(
                    func.lower(Vendor.email) == sender_email,
                    Rfq.status.not_in(closed_statuses),
                )
                .order_by(Rfq.created_at.desc(), Rfq.rfq_code.desc())
            )
            if org_uuid is not None:
                stmt = stmt.where(Rfq.org_id == org_uuid)
            rfq = (await db.execute(stmt)).scalars().first()
        if rfq is None and sender_phone:
            vendor_stmt = select(Vendor).where(Vendor.whatsapp_number.is_not(None))
            if org_uuid is not None:
                vendor_stmt = vendor_stmt.where(Vendor.org_id == org_uuid)
            matching_vendor_ids = [
                candidate.id
                for candidate in (await db.execute(vendor_stmt)).scalars().all()
                if normalise_phone(candidate.whatsapp_number or "") == sender_phone
            ]
            if matching_vendor_ids:
                stmt = (
                    select(Rfq)
                    .join(RfqVendor, RfqVendor.rfq_id == Rfq.id)
                    .where(
                        RfqVendor.vendor_id.in_(matching_vendor_ids),
                        Rfq.status.not_in(closed_statuses),
                    )
                    .order_by(Rfq.created_at.desc(), Rfq.rfq_code.desc())
                )
                if org_uuid is not None:
                    stmt = stmt.where(Rfq.org_id == org_uuid)
                rfq = (await db.execute(stmt)).scalars().first()
        if rfq is None:
            return {"matched": False, "reason": "No RFQ matched this message"}

        vendor: Vendor | None = None
        if sender_email:
            vendor = (
                (
                    await db.execute(
                        select(Vendor).where(
                            Vendor.org_id == rfq.org_id, func.lower(Vendor.email) == sender_email
                        )
                    )
                )
                .scalars()
                .first()
            )
        if vendor is None and sender_phone:
            candidates = (
                (
                    await db.execute(
                        select(Vendor).where(Vendor.org_id == rfq.org_id, Vendor.whatsapp_number.is_not(None))
                    )
                )
                .scalars()
                .all()
            )
            for candidate in candidates:
                if normalise_phone(candidate.whatsapp_number or "") == sender_phone:
                    vendor = candidate
                    break
        if vendor is None:
            return {"matched": False, "reason": "Sender is not a vendor on this RFQ"}

        organization = (
            await db.execute(select(Organization).where(Organization.id == rfq.org_id))
        ).scalar_one()

        attachment_bytes: bytes | None = None
        attachment_name: str | None = None
        attachment_mime: str | None = None
        attachments = payload.get("attachments") or []
        if attachments:
            first = attachments[0]
            content_b64 = first.get("content_base64") or ""
            if content_b64:
                try:
                    content = base64.b64decode(content_b64, validate=True)
                except (binascii.Error, ValueError):
                    content = b""
                if content:
                    try:
                        from app.storage import storage_service

                        attachment_name, mime = storage_service.validate_upload(
                            first.get("filename") or "attachment.pdf",
                            content,
                            first.get("mime_type"),
                        )
                        attachment_bytes = content
                        attachment_mime = mime
                    except Exception as exc:  # pragma: no cover - storage dependent
                        logger.warning("webhook_attachment_rejected: %s", exc)

        quote: Quote | None = None
        try:
            from app.services.orchestration_service import ingest_quote

            quote = await ingest_quote(
                db,
                rfq=rfq,
                vendor=vendor,
                organization=organization,
                raw_text=payload.get("text") or None,
                file_bytes=attachment_bytes,
                filename=attachment_name,
                content_type=attachment_mime,
                source_channel=channel,
                uploaded_by=None,
            )
        except Exception:
            from app.services.quote_service import ingest_raw_quote

            quote = await ingest_raw_quote(
                db,
                rfq=rfq,
                vendor=vendor,
                organization=organization,
                actor=None,
                raw_text=payload.get("text") or None,
                file_bytes=attachment_bytes,
                file_name=attachment_name,
                content_type=attachment_mime,
                source_channel=channel,
            )

        for link in (
            (
                await db.execute(
                    select(RfqVendor).where(RfqVendor.rfq_id == rfq.id, RfqVendor.vendor_id == vendor.id)
                )
            )
            .scalars()
            .all()
        ):
            link.dispatch_status = DispatchStatus.RECEIVED

        await db.commit()
        return {
            "matched": True,
            "rfq_code": rfq.rfq_code,
            "vendor_id": str(vendor.id),
            "quote_id": str(quote.id) if quote else None,
            "parse_status": (quote.status.value if quote else "UNPARSED"),
            "anomalies_count": len(quote.anomalies_json or []) if quote else 0,
        }


@router.get("/whatsapp", response_class=PlainTextResponse)
async def whatsapp_verification(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    challenge = verify_challenge(hub_mode, hub_token, hub_challenge)
    if challenge is None:
        return PlainTextResponse("Forbidden", status_code=403)
    return PlainTextResponse(challenge)


async def _process_whatsapp_event(payload: dict[str, Any], org_id: str | None) -> None:
    """Process Meta messages after acknowledging the webhook quickly."""
    normalised = _normalise_whatsapp_payload(payload)
    batch = normalised.pop("batch", None) or [normalised]
    for message in batch:
        try:
            result = await _match_and_ingest(
                channel=DispatchChannel.WHATSAPP,
                payload=message,
                org_hint=org_id,
            )
            logger.info(
                "whatsapp_inbound_processed matched=%s rfq_code=%s",
                bool(result.get("matched")),
                result.get("rfq_code"),
            )
        except Exception:
            logger.exception("whatsapp_inbound_processing_failed")


@router.post("/whatsapp")
async def whatsapp_inbound(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
    org_id: str | None = Query(default=None),
):
    raw = await request.body()
    if not verify_webhook_signature(raw, x_hub_signature_256):
        logger.warning("whatsapp_signature_rejected")
        return _envelope(401, "Invalid webhook signature", "INVALID_SIGNATURE")
    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        return _envelope(400, "Malformed JSON body", "INVALID_PAYLOAD")

    # Meta expects a fast 2xx acknowledgement. Signature and JSON are checked
    # synchronously; vendor/RFQ matching and quote ingestion run after response.
    background_tasks.add_task(_process_whatsapp_event, payload, org_id)
    return JSONResponse(status_code=200, content={"ok": True, "accepted": True})


@router.post("/email")
@router.post("/inbound-email")
async def email_inbound(
    request: Request,
    x_vendora_signature: str | None = Header(default=None),
    x_inbound_secret: str | None = Header(default=None),
    org_id: str | None = Query(default=None),
):
    payload, raw = await _read_payload(request)

    signature_ok = verify_email_signature(raw, x_vendora_signature)
    if not signature_ok and x_inbound_secret:
        signature_ok = hmac.compare_digest(x_inbound_secret, settings.inbound_email_secret)
    if not signature_ok:
        logger.warning("email_signature_rejected")
        return _envelope(401, "Invalid webhook signature", "INVALID_SIGNATURE")

    normalised = _normalise_email_payload(payload)
    result = await _match_and_ingest(channel=DispatchChannel.EMAIL, payload=normalised, org_hint=org_id)
    if not result.get("matched"):
        return JSONResponse(status_code=202, content={"ok": True, **result})
    return {"ok": True, **result, "message": "Quote ingested from email"}


__all__ = ["router", "verify_email_signature"]
