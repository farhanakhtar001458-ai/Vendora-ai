"""Negotiation draft persistence + dispatch (counter-offers).

Drafting intelligence lives in `app.ai.negotiation_agent`; this service owns the
database side so the API layer stays thin. Counter-offers are never sent without
an explicit `/send` call from a human.
"""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import AuditAction, DispatchChannel, NegotiationStatus, QuoteStatus
from app.models import NegotiationDraft, Organization, Quote, Rfq, User, Vendor
from app.services import scoring_service
from app.services.errors import bad_request, conflict, not_found, service_unavailable
from app.services.rfq_service import audit_quietly, utc_now

logger = logging.getLogger("vendora.negotiation")

__all__ = [
    "draft_to_out",
    "generate_drafts_directly",
    "send_draft",
    "update_draft",
]


def draft_to_out(draft: NegotiationDraft) -> dict[str, Any]:
    vendor = getattr(draft, "vendor", None)
    return {
        "id": draft.id,
        "org_id": draft.org_id,
        "rfq_id": draft.rfq_id,
        "quote_id": draft.quote_id,
        "vendor_id": draft.vendor_id,
        "vendor_name": vendor.company_name if isinstance(vendor, Vendor) else "Unknown vendor",
        "channel": draft.channel,
        "tone": draft.tone,
        "subject": draft.subject,
        "message_body": draft.message_body,
        "target_price": float(draft.target_price) if draft.target_price is not None else None,
        "status": draft.status.value if hasattr(draft.status, "value") else str(draft.status),
        "sent_at": draft.sent_at,
        "created_at": draft.created_at,
    }


def _load_agent():
    try:
        from app.ai import negotiation_agent

        return negotiation_agent
    except ImportError:  # pragma: no cover - only during partial builds
        return None


async def generate_drafts_directly(
    db: AsyncSession,
    *,
    rfq: Rfq,
    organization: Organization,
    actor: User,
    tone: str = "ENGLISH",
    top_n: int = 3,
    quote_ids: list[uuid.UUID] | None = None,
) -> list[NegotiationDraft]:
    """Draft (and persist) counter-offers for the top-N scored quotes."""
    quotes = list(
        (
            await db.execute(
                select(Quote).where(
                    Quote.rfq_id == rfq.id,
                    Quote.org_id == rfq.org_id,
                    Quote.status != QuoteStatus.REJECTED,
                )
            )
        )
        .scalars()
        .all()
    )
    if not quotes:
        raise bad_request("Collect at least one quote before drafting counter-offers", code="NO_QUOTES")
    if quote_ids:
        wanted = set(quote_ids)
        quotes = [q for q in quotes if q.id in wanted]
        if not quotes:
            raise not_found("Quote", code="QUOTE_NOT_FOUND")

    await scoring_service.recalculate_rfq_scores(db, rfq, quotes)
    comparison = scoring_service.build_comparison_payload(rfq, quotes, currency=organization.currency)
    ranked = scoring_service.winning_candidates(comparison, top_n=top_n)

    # Benchmark is the best *per-unit* pre-tax price seen, so it is directly
    # comparable to the vendor's quoted unit price when computing the ask.
    benchmark: Decimal | None = None
    valid_unit_prices = [Decimal(str(q.unit_price)) for q in quotes if Decimal(str(q.unit_price)) > 0]
    if valid_unit_prices:
        benchmark = min(valid_unit_prices).quantize(Decimal("0.01"))

    all_vendor_ids = {q.vendor_id for q in quotes}
    vendors_by_id = {
        v.id: v
        for v in (
            await db.execute(
                select(Vendor).where(Vendor.org_id == rfq.org_id, Vendor.id.in_(all_vendor_ids))
            )
        )
        .scalars()
        .all()
    }

    agent = _load_agent()
    drafts: list[NegotiationDraft] = []
    for row in ranked:
        quote = next((q for q in quotes if q.id == row.quote_id), None)
        if quote is None:  # pragma: no cover - defensive
            continue
        vendor = vendors_by_id.get(quote.vendor_id)
        if vendor is None:  # pragma: no cover - FK guarantees existence
            continue

        other_vendor_names = [
            v.company_name for vid, v in vendors_by_id.items() if vid != vendor.id and v.company_name
        ]
        channel = DispatchChannel.EMAIL if vendor.email else DispatchChannel.WHATSAPP
        message = None
        if agent is not None and hasattr(agent, "draft_counter_offer"):
            try:
                message = await agent.draft_counter_offer(
                    rfq=rfq,
                    quote=quote,
                    vendor=vendor,
                    organization=organization,
                    tone=tone,
                    benchmark_landed_cost=benchmark,
                    rank=row.rank,
                    other_vendor_names=other_vendor_names,
                )
            except Exception:  # pragma: no cover - LLM provider dependent
                logger.exception("counter_offer_generation_failed quote=%s", quote.id)
        if message is None:
            message = _fallback_message(
                rfq=rfq, quote=quote, vendor=vendor, organization=organization, tone=tone
            )

        draft = NegotiationDraft(
            org_id=rfq.org_id,
            rfq_id=rfq.id,
            quote_id=quote.id,
            vendor_id=vendor.id,
            channel=channel,
            tone=tone,
            subject=message.subject,
            message_body=message.body,
            target_price=message.target_price,
            status=NegotiationStatus.DRAFTED,
        )
        draft.vendor = vendor
        db.add(draft)
        drafts.append(draft)

    await db.flush()
    for draft in drafts:
        vendor_ref = getattr(draft, "vendor", None)
        await db.refresh(draft)
        if vendor_ref is not None:
            draft.vendor = vendor_ref
    return drafts


def _fallback_message(*, rfq: Rfq, quote: Quote, vendor: Vendor, organization: Organization, tone: str):
    """Deterministic counter-offer used when the AI module is unavailable."""

    class _Message:
        pass

    from decimal import Decimal

    unit_price = Decimal(str(quote.unit_price))
    target = (unit_price * Decimal("0.97")).quantize(Decimal("0.01"))
    quantity = Decimal(str(getattr(quote, "quantity", None) or rfq.quantity))
    saving = ((unit_price - target) * quantity).quantize(Decimal("0.01"))
    message = _Message()
    message.subject = f"Counter-offer · {rfq.rfq_code} · {rfq.item_name}"
    message.target_price = target
    if tone.upper() == "HINGLISH":
        message.body = (
            f"Namaste {vendor.contact_name or vendor.company_name},\n\n"
            f"{organization.name} ki taraf se {rfq.rfq_code} ke liye aapke quote ke liye dhanyavaad. "
            f"Aapka rate ₹{unit_price} per {rfq.unit} hai; hum ₹{target} per {rfq.unit} par "
            f"order confirm kar sakte hain ({quantity:,.0f} {rfq.unit} ke liye approx "
            f"₹{saving:,.0f} ka difference).\n\n"
            f"Payment terms {quote.credit_days} din, delivery {quote.delivery_days} din tak "
            f"theek hai. Kripya 48 ghante mein confirm karein.\n\n"
            f"Dhanyavaad,\nProcurement Team · {organization.name}"
        )
    else:
        message.body = (
            f"Dear {vendor.contact_name or vendor.company_name},\n\n"
            f"Thank you for quoting on {rfq.rfq_code} ({rfq.item_name}). Your price of "
            f"₹{unit_price} per {rfq.unit} is workable, though we are targeting ₹{target} "
            f"per {rfq.unit} for an immediate order of {quantity:,.0f} {rfq.unit} "
            f"(a difference of about ₹{saving:,.0f}).\n\n"
            f"Your {quote.credit_days}-day credit and {quote.delivery_days}-day delivery are "
            f"in line with our plan. Please confirm the revised rate within 48 hours so we can "
            f"release the purchase order.\n\n"
            f"Regards,\nProcurement Team · {organization.name}"
        )
    return message


async def get_draft_for_org(db: AsyncSession, *, org_id: uuid.UUID, draft_id: uuid.UUID) -> NegotiationDraft:
    draft = (
        await db.execute(
            select(NegotiationDraft).where(NegotiationDraft.id == draft_id, NegotiationDraft.org_id == org_id)
        )
    ).scalar_one_or_none()
    if draft is None:
        raise not_found("Counter-offer draft", code="DRAFT_NOT_FOUND")
    return draft


async def update_draft(
    db: AsyncSession,
    *,
    draft: NegotiationDraft,
    actor: User,
    subject: str | None = None,
    message_body: str | None = None,
    tone: str | None = None,
    channel: DispatchChannel | None = None,
) -> NegotiationDraft:
    if draft.status == NegotiationStatus.SENT:
        raise conflict("A sent counter-offer cannot be edited", code="DRAFT_ALREADY_SENT")
    if subject is not None:
        draft.subject = subject.strip()[:255]
    if message_body is not None:
        draft.message_body = message_body
    if tone is not None:
        draft.tone = tone.upper()
    if channel is not None:
        draft.channel = channel

    await audit_quietly(
        db,
        org_id=draft.org_id,
        user_id=actor.id,
        action=AuditAction.NEGOTIATION_DRAFTED,
        entity_type="negotiation_draft",
        entity_id=draft.id,
        metadata={"updated": True},
    )
    await db.commit()
    await db.refresh(draft)
    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == draft.vendor_id, Vendor.org_id == draft.org_id))
    ).scalar_one_or_none()
    if vendor is not None:
        draft.vendor = vendor
    return draft


async def send_draft(
    db: AsyncSession,
    *,
    draft: NegotiationDraft,
    organization: Organization,
    actor: User,
) -> NegotiationDraft:
    """Human-confirmed send. Never called automatically."""
    if draft.status == NegotiationStatus.SENT:
        raise conflict("This counter-offer was already sent", code="DRAFT_ALREADY_SENT")

    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == draft.vendor_id, Vendor.org_id == draft.org_id))
    ).scalar_one_or_none()
    if vendor is None:  # pragma: no cover - FK guarantees existence
        raise not_found("Vendor")

    channel = draft.channel
    if channel == DispatchChannel.EMAIL and not vendor.email:
        raise bad_request("This vendor has no email address on file", code="VENDOR_NO_EMAIL")
    if channel == DispatchChannel.WHATSAPP and not vendor.whatsapp_number:
        raise bad_request("This vendor has no WhatsApp number on file", code="VENDOR_NO_WHATSAPP")

    reference: str | None = None
    if channel == DispatchChannel.EMAIL:
        email_client = _load_client("app.integrations.email_client")
        if email_client is None:
            raise service_unavailable("Email dispatch is not configured", code="EMAIL_UNAVAILABLE")
        result = await email_client.send_email(
            to=vendor.email, subject=draft.subject, body_text=draft.message_body
        )
        if not result.ok:
            raise service_unavailable(
                result.error or "Email provider rejected the message", code="EMAIL_SEND_FAILED"
            )
        reference = result.reference
    elif channel == DispatchChannel.WHATSAPP:
        whatsapp_client = _load_client("app.integrations.whatsapp_client")
        if whatsapp_client is None:
            raise service_unavailable("WhatsApp dispatch is not configured", code="WHATSAPP_UNAVAILABLE")
        result = await whatsapp_client.send_whatsapp(to=vendor.whatsapp_number, body_text=draft.message_body)
        if not result.ok:
            raise service_unavailable(
                result.error or "WhatsApp provider rejected the message", code="WHATSAPP_SEND_FAILED"
            )
        reference = result.reference
    else:  # pragma: no cover - guarded by the DB enum
        raise bad_request("Unsupported channel for counter-offers", code="CHANNEL_UNSUPPORTED")

    draft.status = NegotiationStatus.SENT
    draft.sent_at = utc_now()
    draft.dispatch_reference = reference

    rfq = (
        await db.execute(select(Rfq).where(Rfq.id == draft.rfq_id, Rfq.org_id == draft.org_id))
    ).scalar_one_or_none()
    from app.enums import RfqStatus

    if rfq is not None and rfq.status in {
        RfqStatus.DISPATCHED,
        RfqStatus.COLLECTING_QUOTES,
        RfqStatus.UNDER_REVIEW,
    }:
        rfq.status = RfqStatus.NEGOTIATING

    await audit_quietly(
        db,
        org_id=draft.org_id,
        user_id=actor.id,
        action=AuditAction.NEGOTIATION_SENT,
        entity_type="negotiation_draft",
        entity_id=draft.id,
        metadata={
            "vendor": vendor.company_name,
            "channel": channel.value,
            "reference": reference,
            "target_price": float(draft.target_price) if draft.target_price is not None else None,
        },
    )
    await db.commit()
    await db.refresh(draft)
    draft.vendor = vendor
    return draft


def _load_client(path: str):
    try:
        module_name, _, attribute = path.rpartition(".")
        return __import__(module_name, fromlist=[attribute])
    except ImportError:  # pragma: no cover - only during partial builds
        return None
