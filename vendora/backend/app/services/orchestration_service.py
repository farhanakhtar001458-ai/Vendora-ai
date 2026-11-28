"""End-to-end procurement pipeline.

One place that composes the module boundaries so the API layer, the inbound
webhooks and the dev simulator all run the *same* code path:

    Create RFQ → Dispatch → Inbound/Upload Quote → Store file → AI parse →
    Score → Draft counter-offer → Send → Approve & Issue PO PDF → Audit log

Every function commits nothing implicitly except where noted; callers own the
transaction so a failure halfway through never leaves a half-written pipeline.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import AuditAction, DispatchChannel, DispatchStatus, QuoteStatus, RfqStatus
from app.models import (
    NegotiationDraft,
    Organization,
    PurchaseOrder,
    Quote,
    Rfq,
    RfqVendor,
    User,
    Vendor,
)
from app.services import rfq_service, scoring_service
from app.services.errors import bad_request, conflict, not_found
from app.services.negotiation_service import generate_drafts_directly, send_draft
from app.services.purchase_order_service import approve_purchase_order, create_purchase_order
from app.services.quote_service import ingest_raw_quote
from app.services.rfq_service import audit_quietly, utc_now

logger = logging.getLogger("vendora.orchestration")

__all__ = [
    "approve_purchase_order",
    "build_comparison",
    "create_purchase_order",
    "dispatch_rfq",
    "generate_negotiation_drafts",
    "ingest_quote",
    "pipeline_snapshot",
    "refresh_and_score",
    "send_negotiation",
]


# --------------------------------------------------------------------------- #
# 1. Dispatch
# --------------------------------------------------------------------------- #


async def dispatch_rfq(
    db: AsyncSession,
    *,
    rfq: Rfq,
    rfq_vendors: list[RfqVendor],
    organization: Organization,
    channels: DispatchChannel | None = None,
    actor: User | None = None,
) -> list[dict[str, Any]]:
    """Send an RFQ to each vendor over its configured channels.

    Returns one result dict per vendor link:
    `{vendor_id, channel, status, reference, error}`. Provider failures are
    captured per vendor (never raised) so a single bad number cannot block a
    dispatch batch.
    """
    if rfq.status in {RfqStatus.CANCELLED, RfqStatus.CLOSED, RfqStatus.PO_ISSUED}:
        raise conflict("This RFQ is closed and cannot be dispatched", code="RFQ_CLOSED")
    if not rfq_vendors:
        raise bad_request("Add at least one vendor before dispatching", code="NO_VENDORS")

    from app.integrations import email_client, message_templates, whatsapp_client

    results: list[dict[str, Any]] = []
    any_sent = False

    vendor_ids = [link.vendor_id for link in rfq_vendors]
    vendors_by_id: dict[uuid.UUID, Vendor] = {}
    if vendor_ids:
        vendors_by_id = {
            vendor.id: vendor
            for vendor in (
                await db.execute(
                    select(Vendor).where(
                        Vendor.org_id == rfq.org_id, Vendor.id.in_(vendor_ids)
                    )
                )
            )
            .scalars()
            .all()
        }

    for link in rfq_vendors:
        vendor = vendors_by_id.get(link.vendor_id)
        if vendor is None:  # pragma: no cover - FK guarantees existence
            continue

        channel = channels or link.dispatch_channel
        transports = rfq_service.channel_list(channel)
        reference: str | None = None
        error: str | None = None

        for transport in transports:
            if transport == DispatchChannel.EMAIL:
                if not vendor.email:
                    error = "Vendor has no email address on file"
                    continue
                subject, text, html = message_templates.rfq_email(
                    organization=organization.name, rfq=rfq,
                    vendor_name=vendor.contact_name or vendor.company_name,
                )
                result = await email_client.send_email(
                    to=vendor.email, subject=subject, body_text=text, body_html=html
                )
            elif transport == DispatchChannel.WHATSAPP:
                if not vendor.whatsapp_number:
                    error = "Vendor has no WhatsApp number on file"
                    continue
                result = await whatsapp_client.send_whatsapp(
                    to=vendor.whatsapp_number,
                    body_text=message_templates.whatsapp_rfq(
                        organization=organization.name, rfq=rfq
                    ),
                )
            else:  # pragma: no cover - MANUAL has no transport
                continue

            if result.ok:
                reference = result.reference or reference
                error = None
            else:
                error = result.error or f"{transport.value} dispatch failed"

        await rfq_service.mark_dispatched(
            link, channel=channel, reference=reference, error=error
        )
        if error is None:
            any_sent = True
        results.append(
            {
                "vendor_id": link.vendor_id,
                "channel": channel.value,
                "status": link.dispatch_status.value,
                "reference": reference,
                "error": error,
            }
        )

    if any_sent:
        rfq.dispatched_at = rfq.dispatched_at or utc_now()
        if rfq.status == RfqStatus.DRAFT:
            rfq.status = RfqStatus.DISPATCHED

    await audit_quietly(
        db,
        org_id=rfq.org_id,
        user_id=actor.id if actor else None,
        action=AuditAction.RFQ_DISPATCHED,
        entity_type="rfq",
        entity_id=rfq.id,
        metadata={
            "rfq_code": rfq.rfq_code,
            "vendors": len(results),
            "sent": sum(1 for item in results if item["status"] == DispatchStatus.SENT.value),
            "failed": sum(1 for item in results if item["status"] == DispatchStatus.FAILED.value),
            "channels": channels.value if channels else "PER_VENDOR",
        },
    )
    await db.flush()
    return results


# --------------------------------------------------------------------------- #
# 2. Inbound quote ingestion (webhooks, uploads, simulator)
# --------------------------------------------------------------------------- #


async def ingest_quote(
    db: AsyncSession,
    *,
    rfq: Rfq,
    vendor: Vendor,
    organization: Organization,
    raw_text: str | None = None,
    file_bytes: bytes | None = None,
    filename: str | None = None,
    content_type: str | None = None,
    source_channel: DispatchChannel = DispatchChannel.EMAIL,
    uploaded_by: User | None = None,
) -> Quote:
    """Store + AI-parse an inbound quotation, then re-score the RFQ."""
    if rfq.status in {RfqStatus.CANCELLED, RfqStatus.CLOSED}:
        raise conflict("This RFQ is closed for new quotes", code="RFQ_CLOSED")

    quote = await ingest_raw_quote(
        db,
        rfq=rfq,
        vendor=vendor,
        organization=organization,
        actor=uploaded_by,
        raw_text=raw_text,
        file_bytes=file_bytes,
        file_name=filename,
        content_type=content_type,
        source_channel=source_channel,
    )

    for link in (
        await db.execute(
            select(RfqVendor).where(
                RfqVendor.rfq_id == rfq.id, RfqVendor.vendor_id == vendor.id
            )
        )
    ).scalars().all():
        link.dispatch_status = DispatchStatus.RECEIVED

    await refresh_and_score(db, rfq)
    await db.flush()
    logger.info(
        "quote_ingested rfq=%s vendor=%s quote=%s status=%s",
        rfq.rfq_code,
        vendor.company_name,
        quote.id,
        quote.status.value,
    )
    return quote


async def refresh_and_score(db: AsyncSession, rfq: Rfq) -> list[Quote]:
    """Recompute RFQ status and every quote's weighted AI score."""
    quotes = list(
        (
            await db.execute(
                select(Quote).where(Quote.rfq_id == rfq.id, Quote.org_id == rfq.org_id)
            )
        )
        .scalars()
        .all()
    )
    await rfq_service.refresh_rfq_status(db, rfq)
    await scoring_service.recalculate_rfq_scores(db, rfq, quotes)
    return quotes


# --------------------------------------------------------------------------- #
# 3. Comparison
# --------------------------------------------------------------------------- #


async def build_comparison(db: AsyncSession, *, rfq: Rfq) -> Any:
    """Return the scored comparison matrix for one RFQ."""
    quotes = await refresh_and_score(db, rfq)
    organization = (
        await db.execute(select(Organization).where(Organization.id == rfq.org_id))
    ).scalar_one()
    creator = (
        await db.execute(select(User.full_name).where(User.id == rfq.created_by))
    ).scalar_one_or_none()
    return scoring_service.build_comparison_payload(
        rfq, quotes, currency=organization.currency, created_by_name=creator
    )


# --------------------------------------------------------------------------- #
# 4. Negotiation
# --------------------------------------------------------------------------- #


async def generate_negotiation_drafts(
    db: AsyncSession,
    *,
    rfq: Rfq,
    organization: Organization,
    actor: User,
    tone: str = "ENGLISH",
    top_n: int = 3,
    quote_ids: list[uuid.UUID] | None = None,
) -> list[NegotiationDraft]:
    """Draft counter-offers for the top-N vendors (never sent automatically)."""
    drafts = await generate_drafts_directly(
        db,
        rfq=rfq,
        organization=organization,
        actor=actor,
        tone=tone,
        top_n=top_n,
        quote_ids=quote_ids,
    )
    if drafts and rfq.status in {RfqStatus.DISPATCHED, RfqStatus.COLLECTING_QUOTES,
                                 RfqStatus.UNDER_REVIEW}:
        rfq.status = RfqStatus.NEGOTIATING
    await db.flush()
    return drafts


async def send_negotiation(
    db: AsyncSession,
    *,
    draft: NegotiationDraft,
    organization: Organization,
    actor: User,
) -> NegotiationDraft:
    """Human-confirmed dispatch of one counter-offer."""
    return await send_draft(db, draft=draft, organization=organization, actor=actor)


# --------------------------------------------------------------------------- #
# 5. Purchase order
# --------------------------------------------------------------------------- #


async def create_purchase_order_from_quote(
    db: AsyncSession,
    *,
    rfq: Rfq,
    quote: Quote,
    actor: User,
    notes: str | None = None,
) -> PurchaseOrder:
    return await create_purchase_order(db, rfq=rfq, quote=quote, actor=actor, notes=notes)


async def issue_purchase_order(
    db: AsyncSession,
    *,
    po: PurchaseOrder,
    actor: User,
    organization: Organization,
) -> PurchaseOrder:
    """Approve → render PDF → store → audit → notify vendor."""
    return await approve_purchase_order(db, po=po, actor=actor, organization=organization)


# --------------------------------------------------------------------------- #
# 6. Snapshot for the dev simulator / dashboards
# --------------------------------------------------------------------------- #


async def pipeline_snapshot(db: AsyncSession, *, rfq: Rfq) -> dict[str, Any]:
    """Compact state of an RFQ's pipeline, used by the simulator response."""
    quotes = list(
        (
            await db.execute(
                select(Quote).where(Quote.rfq_id == rfq.id, Quote.org_id == rfq.org_id)
            )
        )
        .scalars()
        .all()
    )
    comparison = await build_comparison(db, rfq=rfq)
    drafts = (
        await db.execute(
            select(NegotiationDraft).where(NegotiationDraft.rfq_id == rfq.id)
        )
    ).scalars().all()
    po = (
        await db.execute(select(PurchaseOrder).where(PurchaseOrder.rfq_id == rfq.id))
    ).scalars().first()
    return {
        "rfq_id": str(rfq.id),
        "rfq_code": rfq.rfq_code,
        "status": rfq.status.value,
        "quote_count": len(quotes),
        "quotes_with_anomalies": sum(1 for q in quotes if q.anomalies_json),
        "avg_confidence": (
            float(sum(Decimal(str(q.confidence_score)) for q in quotes) / len(quotes))
            if quotes
            else 0.0
        ),
        "lowest_landed_cost": comparison.lowest_landed_cost,
        "highest_landed_cost": comparison.highest_landed_cost,
        "potential_savings": comparison.potential_savings,
        "ranked_vendors": [
            {"vendor": row.vendor_name, "ai_score": row.ai_score, "rank": row.rank}
            for row in comparison.rows
        ],
        "drafts": len(drafts),
        "purchase_order": {
            "po_number": po.po_number,
            "status": po.status.value,
            "has_pdf": bool(po.pdf_storage_key),
        }
        if po
        else None,
    }


async def load_rfq_for_org(db: AsyncSession, *, org_id: uuid.UUID, rfq_id: uuid.UUID) -> Rfq:
    rfq = (
        await db.execute(select(Rfq).where(Rfq.id == rfq_id, Rfq.org_id == org_id))
    ).scalar_one_or_none()
    if rfq is None:
        raise not_found("RFQ", code="RFQ_NOT_FOUND")
    return rfq


async def deadline_days(rfq: Rfq, *, today: date | None = None) -> int:
    return (rfq.deadline - (today or utc_now().date())).days


async def mark_quote_status(
    db: AsyncSession, *, quote: Quote, status: QuoteStatus
) -> Quote:
    quote.status = status
    await db.flush()
    return quote
