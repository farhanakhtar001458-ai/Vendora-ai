"""RFQ domain service: codes, status transitions, serialisation, auditing.

This module is the shared vocabulary for RFQ-shaped work used by the API layer,
the orchestration service and the dev simulator.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import AuditAction, DispatchChannel, DispatchStatus, QuoteStatus, RfqStatus
from app.models import Organization, PurchaseOrder, Quote, Rfq, RfqVendor, User, Vendor
from app.schemas.rfq import RfqOut, RfqVendorOut
from app.services.costing import compute_landed_cost  # re-exported for compatibility

logger = logging.getLogger("vendora.rfq")

__all__ = [
    "ACTIVE_RFQ_STATUSES",
    "TERMINAL_RFQ_STATUSES",
    "RFQ_SEQUENCE_ATTEMPTS",
    "audit_quietly",
    "build_rfq_out",
    "build_rfq_vendor_out",
    "compute_landed_cost",
    "ensure_vendor_ids",
    "next_po_number",
    "next_rfq_code",
    "quote_to_out",
    "refresh_rfq_status",
    "utc_now",
]

ACTIVE_RFQ_STATUSES = {
    RfqStatus.DRAFT,
    RfqStatus.DISPATCHED,
    RfqStatus.COLLECTING_QUOTES,
    RfqStatus.UNDER_REVIEW,
    RfqStatus.NEGOTIATING,
    RfqStatus.APPROVED,
}
TERMINAL_RFQ_STATUSES = {RfqStatus.PO_ISSUED, RfqStatus.CLOSED, RfqStatus.CANCELLED}
RFQ_SEQUENCE_ATTEMPTS = 6


def utc_now() -> datetime:
    return datetime.now(UTC)


async def audit_quietly(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID | None,
    action: AuditAction,
    entity_type: str,
    entity_id: uuid.UUID | str | None = None,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Best-effort audit write that can never break a business transaction.

    Imported lazily so this module stays importable in isolation while the
    auth/audit module is still being developed in parallel.
    """
    try:
        from app.services.audit_service import log_audit
    except ImportError:  # pragma: no cover - only during partial builds
        logger.debug("audit_service unavailable; skipping %s", action)
        return
    try:
        await log_audit(
            db,
            org_id=org_id,
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata=metadata,
            ip_address=ip_address,
        )
    except Exception:  # pragma: no cover - auditing must never break a request
        logger.exception("audit_write_failed action=%s entity=%s", action, entity_type)


async def _next_sequence(
    db: AsyncSession,
    *,
    model: type[Rfq] | type[PurchaseOrder],
    column,  # noqa: ANN001 - SQLAlchemy InstrumentedAttribute
    prefix: str,
    org_id: uuid.UUID,
    year: int,
) -> str:
    pattern = f"{prefix}-{year}-%"
    for _ in range(RFQ_SEQUENCE_ATTEMPTS):
        latest = (
            await db.execute(
                select(func.max(column)).where(
                    model.org_id == org_id, column.like(pattern)
                )
            )
        ).scalar_one_or_none()
        next_number = 1
        if latest:
            try:
                next_number = int(str(latest).rsplit("-", 1)[1]) + 1
            except (IndexError, ValueError):  # pragma: no cover - corrupt legacy code
                next_number = 1
        candidate = f"{prefix}-{year}-{next_number:04d}"
        exists = (
            await db.execute(
                select(func.count())
                .select_from(model)
                .where(model.org_id == org_id, column == candidate)
            )
        ).scalar_one()
        if not exists:
            return candidate
        # A concurrent request took the number; retry inside the same savepoint
        # by flushing outstanding writes so the next MAX() sees them.
        await db.flush()
    raise RuntimeError(f"Could not allocate a unique {prefix} number")


async def next_rfq_code(db: AsyncSession, org_id: uuid.UUID, *, year: int | None = None) -> str:
    return await _next_sequence(
        db,
        model=Rfq,
        column=Rfq.rfq_code,
        prefix="VND-RFQ",
        org_id=org_id,
        year=year or utc_now().year,
    )


async def next_po_number(db: AsyncSession, org_id: uuid.UUID, *, year: int | None = None) -> str:
    return await _next_sequence(
        db,
        model=PurchaseOrder,
        column=PurchaseOrder.po_number,
        prefix="VND-PO",
        org_id=org_id,
        year=year or utc_now().year,
    )


async def ensure_vendor_ids(
    db: AsyncSession, org_id: uuid.UUID, vendor_ids: list[uuid.UUID]
) -> list[Vendor]:
    """Return the org's vendors for `vendor_ids`; 422 when any id is foreign."""
    unique_ids = list(dict.fromkeys(vendor_ids))
    vendors = list(
        (
            await db.execute(
                select(Vendor).where(
                    Vendor.org_id == org_id,
                    Vendor.id.in_(unique_ids),
                    Vendor.is_archived.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    if len(vendors) != len(unique_ids):
        from app.services.errors import unprocessable

        raise unprocessable(
            "One or more vendors do not exist in your organization or are archived",
            fields={"vendor_ids": "Select active vendors from your directory"},
            code="INVALID_VENDOR",
        )
    return vendors


def _deadline_state(rfq: Rfq) -> None:  # pragma: no cover - documentation helper
    """Deadlines are dates; comparisons are done in the API layer."""


async def refresh_rfq_status(db: AsyncSession, rfq: Rfq) -> Rfq:
    """Advance RFQ status based on quote coverage (never downgrades a PO state)."""
    if rfq.status in TERMINAL_RFQ_STATUSES or rfq.status == RfqStatus.NEGOTIATING:
        return rfq

    vendor_count = (
        await db.execute(
            select(func.count()).select_from(RfqVendor).where(RfqVendor.rfq_id == rfq.id)
        )
    ).scalar_one()
    quote_count = (
        await db.execute(
            select(func.count())
            .select_from(Quote)
            .where(
                Quote.rfq_id == rfq.id,
                Quote.status != QuoteStatus.REJECTED,
            )
        )
    ).scalar_one()

    if quote_count == 0:
        new_status = RfqStatus.DISPATCHED if rfq.dispatched_at else RfqStatus.DRAFT
    elif quote_count < vendor_count:
        new_status = RfqStatus.COLLECTING_QUOTES
    else:
        new_status = RfqStatus.UNDER_REVIEW

    # Only forward-progress; never regress an approved RFQ.
    order = [
        RfqStatus.DRAFT,
        RfqStatus.DISPATCHED,
        RfqStatus.COLLECTING_QUOTES,
        RfqStatus.UNDER_REVIEW,
        RfqStatus.NEGOTIATING,
        RfqStatus.APPROVED,
        RfqStatus.PO_ISSUED,
        RfqStatus.CLOSED,
    ]
    try:
        if order.index(new_status) > order.index(rfq.status):
            rfq.status = new_status
    except ValueError:  # pragma: no cover - cancelled rows are filtered above
        rfq.status = new_status
    return rfq


def build_rfq_out(
    rfq: Rfq,
    *,
    vendor_count: int = 0,
    quote_count: int = 0,
    lowest_landed_cost: Decimal | None = None,
    currency: str = "INR",
    created_by_name: str | None = None,
) -> RfqOut:
    creator = created_by_name
    if creator is None:
        creator_user = getattr(rfq, "created_by_user", None)
        if isinstance(creator_user, User):
            creator = creator_user.full_name
    return RfqOut(
        id=rfq.id,
        org_id=rfq.org_id,
        created_by=rfq.created_by,
        created_by_name=creator or "—",
        rfq_code=rfq.rfq_code,
        title=rfq.title,
        item_name=rfq.item_name,
        quantity=float(rfq.quantity),
        unit=rfq.unit,
        specs=rfq.specs,
        target_budget=float(rfq.target_budget) if rfq.target_budget is not None else None,
        deadline=rfq.deadline,
        status=rfq.status,
        dispatched_at=rfq.dispatched_at,
        created_at=rfq.created_at,
        vendor_count=vendor_count,
        quote_count=quote_count,
        lowest_landed_cost=float(lowest_landed_cost) if lowest_landed_cost is not None else None,
        target_currency=currency,
    )


def build_rfq_vendor_out(link: RfqVendor) -> RfqVendorOut:
    vendor = link.vendor
    return RfqVendorOut(
        id=link.id,
        vendor_id=link.vendor_id,
        vendor_name=vendor.company_name if vendor else "Unknown vendor",
        vendor_email=vendor.email if vendor else None,
        vendor_whatsapp=vendor.whatsapp_number if vendor else None,
        dispatch_channel=link.dispatch_channel,
        dispatch_status=link.dispatch_status.value
        if isinstance(link.dispatch_status, DispatchStatus)
        else str(link.dispatch_status),
        dispatched_at=link.dispatched_at,
        last_error=link.last_error,
    )


def quote_to_out(quote: Quote, *, vendor: Vendor | None = None) -> dict[str, Any]:
    """Serialise a Quote row to the contract `Quote` shape."""
    subject_vendor = vendor or getattr(quote, "vendor", None)
    landed = Decimal(str(quote.total_landed_cost or 0))
    gst_percent = Decimal(str(quote.gst_percent or 0))
    freight = Decimal(str(quote.freight_cost or 0))
    unit_price = Decimal(str(quote.unit_price or 0))
    quantity = Decimal(str(getattr(quote, "quantity", None) or _infer_quantity(quote, landed)))
    subtotal = (unit_price * quantity).quantize(Decimal("0.01"))
    gst_amount = ((subtotal + freight) * gst_percent / Decimal("100")).quantize(Decimal("0.01"))
    return {
        "id": quote.id,
        "org_id": quote.org_id,
        "rfq_id": quote.rfq_id,
        "vendor_id": quote.vendor_id,
        "vendor_name": subject_vendor.company_name if subject_vendor else "Unknown vendor",
        "vendor_rating": float(subject_vendor.rating) if subject_vendor else None,
        "unit_price": float(unit_price),
        "gst_percent": float(gst_percent),
        "freight_cost": float(freight),
        "subtotal": float(subtotal),
        "gst_amount": float(gst_amount),
        "total_landed_cost": float(landed),
        "credit_days": int(quote.credit_days or 0),
        "delivery_days": int(quote.delivery_days or 0),
        "validity_date": quote.validity_date,
        "ai_score": float(quote.ai_score or 0),
        "confidence_score": float(quote.confidence_score or 0),
        "anomalies": list(quote.anomalies_json or []),
        "raw_text": quote.raw_text,
        "raw_file_key": quote.raw_file_key,
        "raw_file_name": quote.raw_file_name,
        "has_file": bool(quote.raw_file_key),
        "status": quote.status,
        "source_channel": quote.source_channel,
        "created_at": quote.created_at,
    }


def _infer_quantity(quote: Quote, landed: Decimal) -> Decimal:
    """Best-effort quantity when the quote row is detached from its RFQ."""
    rfq = getattr(quote, "rfq", None)
    if isinstance(rfq, Rfq):
        return Decimal(str(rfq.quantity))
    unit = Decimal(str(quote.unit_price or 0))
    if unit > 0 and landed > 0:
        return (landed / unit).quantize(Decimal("0.001"))
    return Decimal("1")


def days_to_deadline(deadline: date, *, today: date | None = None) -> int:
    return (deadline - (today or utc_now().date())).days


async def load_rfq_bundle(
    db: AsyncSession, *, org_id: uuid.UUID, rfq_id: uuid.UUID
) -> tuple[Rfq, Organization, list[RfqVendor], list[Quote]] | None:
    """Load an RFQ with its org, vendor links and quotes in one place."""
    rfq = (
        await db.execute(select(Rfq).where(Rfq.id == rfq_id, Rfq.org_id == org_id))
    ).scalar_one_or_none()
    if rfq is None:
        return None
    organization = (
        await db.execute(select(Organization).where(Organization.id == org_id))
    ).scalar_one()
    links = list(
        (
            await db.execute(
                select(RfqVendor)
                .where(RfqVendor.rfq_id == rfq.id, RfqVendor.org_id == org_id)
                .order_by(RfqVendor.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    quotes = list(
        (
            await db.execute(
                select(Quote)
                .where(Quote.rfq_id == rfq.id, Quote.org_id == org_id)
                .order_by(Quote.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return rfq, organization, links, quotes


def channel_list(channel: DispatchChannel) -> list[DispatchChannel]:
    """Expand a channel choice into the concrete transports to use."""
    if channel == DispatchChannel.BOTH:
        return [DispatchChannel.EMAIL, DispatchChannel.WHATSAPP]
    if channel == DispatchChannel.MANUAL:
        return []
    return [channel]


async def mark_dispatched(
    link: RfqVendor, *, channel: DispatchChannel, reference: str | None, error: str | None
) -> None:
    """Persist the outcome of one dispatch attempt."""
    link.dispatch_channel = channel
    if error:
        link.dispatch_status = DispatchStatus.FAILED
        link.last_error = error
    else:
        link.dispatch_status = DispatchStatus.SENT
        link.dispatched_at = utc_now()
        link.dispatch_reference = reference
        link.last_error = None


async def safe_commit(db: AsyncSession, *, retries: int = 3) -> None:
    """Commit with a small retry loop for unique-constraint races."""
    for attempt in range(retries):
        try:
            await db.commit()
            return
        except IntegrityError:
            await db.rollback()
            if attempt == retries - 1:
                raise
