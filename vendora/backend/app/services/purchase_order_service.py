"""Purchase order creation, approval, PDF generation and cancellation.

Approval is the only binding step: a PO stays `PENDING_APPROVAL` until an
APPROVER or ADMIN explicitly confirms. BUYERs can raise a PO but never approve
one, and orders above `Organization.approval_threshold_amount` are flagged for
escalation in the audit trail.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.enums import AuditAction, PoStatus, QuoteStatus, RfqStatus
from app.models import Organization, PurchaseOrder, Quote, Rfq, User, Vendor
from app.services.errors import bad_request, conflict, forbidden, not_found, service_unavailable
from app.services.rfq_service import audit_quietly, next_po_number, utc_now

logger = logging.getLogger("vendora.purchase_orders")

__all__ = [
    "APPROVER_ROLES",
    "approve_purchase_order",
    "cancel_purchase_order",
    "create_purchase_order",
    "get_purchase_order_for_org",
    "po_to_out",
]

APPROVER_ROLES = {"ADMIN", "APPROVER"}


def po_to_out(
    po: PurchaseOrder, *, rfq: Rfq | None = None, vendor: Vendor | None = None, approver: User | None = None
) -> dict:
    rfq = rfq or getattr(po, "rfq", None)
    vendor = vendor or getattr(po, "vendor", None)
    approver = approver or getattr(po, "approver", None)
    return {
        "id": po.id,
        "org_id": po.org_id,
        "po_number": po.po_number,
        "rfq_id": po.rfq_id,
        "rfq_code": rfq.rfq_code if isinstance(rfq, Rfq) else "—",
        "rfq_title": rfq.title if isinstance(rfq, Rfq) else "—",
        "winning_quote_id": po.winning_quote_id,
        "vendor_id": po.vendor_id,
        "vendor_name": vendor.company_name if isinstance(vendor, Vendor) else "Unknown vendor",
        "total_amount": float(po.total_amount),
        "status": po.status,
        "pdf_storage_key": po.pdf_storage_key,
        "has_pdf": bool(po.pdf_storage_key),
        "approved_by": po.approved_by,
        "approved_by_name": approver.full_name if isinstance(approver, User) else None,
        "approved_at": po.approved_at,
        "created_at": po.created_at,
    }


async def get_purchase_order_for_org(
    db: AsyncSession, *, org_id: uuid.UUID, po_id: uuid.UUID
) -> PurchaseOrder:
    po = (
        await db.execute(
            select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.org_id == org_id)
        )
    ).scalar_one_or_none()
    if po is None:
        raise not_found("Purchase order", code="PO_NOT_FOUND")
    return po


async def create_purchase_order(
    db: AsyncSession,
    *,
    rfq: Rfq,
    quote: Quote,
    actor: User,
    notes: str | None = None,
) -> PurchaseOrder:
    if quote.rfq_id != rfq.id:
        raise bad_request("The selected quote does not belong to this RFQ", code="QUOTE_RFQ_MISMATCH")
    if quote.status == QuoteStatus.REJECTED:
        raise bad_request("A rejected quote cannot be approved for a purchase order", code="QUOTE_REJECTED")

    existing = (
        (
            await db.execute(
                select(PurchaseOrder).where(
                    PurchaseOrder.rfq_id == rfq.id,
                    PurchaseOrder.org_id == rfq.org_id,
                    PurchaseOrder.status != PoStatus.CANCELLED,
                )
            )
        )
        .scalars()
        .first()
    )
    if existing is not None:
        raise conflict(
            f"A purchase order ({existing.po_number}) already exists for this RFQ",
            code="PO_ALREADY_EXISTS",
        )

    po = PurchaseOrder(
        org_id=rfq.org_id,
        po_number=await next_po_number(db, rfq.org_id),
        rfq_id=rfq.id,
        winning_quote_id=quote.id,
        vendor_id=quote.vendor_id,
        total_amount=quote.total_landed_cost,
        status=PoStatus.PENDING_APPROVAL,
        created_by=actor.id,
    )
    db.add(po)
    quote.status = QuoteStatus.SELECTED
    if rfq.status not in {RfqStatus.CANCELLED, RfqStatus.CLOSED}:
        rfq.status = RfqStatus.APPROVED

    await db.flush()
    await audit_quietly(
        db,
        org_id=rfq.org_id,
        user_id=actor.id,
        action=AuditAction.PO_CREATED,
        entity_type="purchase_order",
        entity_id=po.id,
        metadata={
            "po_number": po.po_number,
            "rfq_code": rfq.rfq_code,
            "total_amount": float(po.total_amount),
            "notes": notes,
        },
    )
    return po


async def approve_purchase_order(
    db: AsyncSession,
    *,
    po: PurchaseOrder,
    actor: User,
    organization: Organization,
    deliver_to_vendor: bool = True,
) -> PurchaseOrder:
    """Approve (and issue) a PO: role gate → PDF → storage → audit → optional send."""
    if actor.role.value not in APPROVER_ROLES:
        raise forbidden(
            "Purchase orders can only be approved by an APPROVER or ADMIN",
            code="APPROVAL_ROLE_REQUIRED",
        )
    if po.status == PoStatus.ISSUED:
        raise conflict("This purchase order is already issued", code="PO_ALREADY_ISSUED")
    if po.status == PoStatus.CANCELLED:
        raise conflict("A cancelled purchase order cannot be approved", code="PO_CANCELLED")

    rfq = (
        await db.execute(select(Rfq).where(Rfq.id == po.rfq_id, Rfq.org_id == po.org_id))
    ).scalar_one_or_none()
    quote = (
        await db.execute(select(Quote).where(Quote.id == po.winning_quote_id, Quote.org_id == po.org_id))
    ).scalar_one_or_none()
    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == po.vendor_id, Vendor.org_id == po.org_id))
    ).scalar_one_or_none()
    if rfq is None or quote is None or vendor is None:  # pragma: no cover - FK guarantees existence
        raise not_found("Purchase order context")

    pdf_bytes, filename, storage_key, warnings = await _render_and_store_po(
        po=po, rfq=rfq, quote=quote, vendor=vendor, organization=organization, approver=actor
    )

    po.status = PoStatus.ISSUED
    po.approved_by = actor.id
    po.approved_at = utc_now()
    po.pdf_storage_key = storage_key
    rfq.status = RfqStatus.PO_ISSUED
    rfq.closed_at = po.approved_at

    threshold_breached = Decimal(str(po.total_amount)) > Decimal(str(organization.approval_threshold_amount))
    await audit_quietly(
        db,
        org_id=po.org_id,
        user_id=actor.id,
        action=AuditAction.PO_APPROVED,
        entity_type="purchase_order",
        entity_id=po.id,
        metadata={
            "po_number": po.po_number,
            "rfq_code": rfq.rfq_code,
            "total_amount": float(po.total_amount),
            "threshold_escalation": bool(threshold_breached),
            "approval_threshold": float(organization.approval_threshold_amount),
            "pdf_storage_key": storage_key,
            "warnings": warnings,
        },
    )
    if storage_key:
        await audit_quietly(
            db,
            org_id=po.org_id,
            user_id=actor.id,
            action=AuditAction.PO_PDF_GENERATED,
            entity_type="purchase_order",
            entity_id=po.id,
            metadata={"po_number": po.po_number, "filename": filename, "bytes": len(pdf_bytes)},
        )

    if deliver_to_vendor:
        await _email_po(
            po=po, rfq=rfq, vendor=vendor, organization=organization, pdf_bytes=pdf_bytes, filename=filename
        )

    await db.flush()
    return po


async def _render_and_store_po(
    *,
    po: PurchaseOrder,
    rfq: Rfq,
    quote: Quote,
    vendor: Vendor,
    organization: Organization,
    approver: User,
) -> tuple[bytes, str, str | None, list[str]]:
    """Generate the PO PDF and upload it; degrades gracefully but never silently."""
    warnings: list[str] = []
    generator = _load("app.pdf.po_generator", "generate_po_pdf")
    if generator is None:
        raise service_unavailable(
            "PDF generation is unavailable; configure the PDF module before approving",
            code="PDF_UNAVAILABLE",
        )
    pdf_bytes, filename = await generator(
        po=po,
        rfq=rfq,
        quote=quote,
        vendor=vendor,
        organization=organization,
        approver_name=approver.full_name,
        output_dir=settings.local_storage_path / "tmp",
    )

    storage_key: str | None = None
    storage = _load("app.storage.storage_service", "upload_file")
    if storage is None:
        warnings.append("storage_unavailable: PO PDF not archived")
    else:
        storage_key = await storage(
            org_id=po.org_id,
            key_prefix="purchase-orders",
            filename=filename,
            content=pdf_bytes,
            content_type="application/pdf",
        )
    return pdf_bytes, filename, storage_key, warnings


async def _email_po(
    *,
    po: PurchaseOrder,
    rfq: Rfq,
    vendor: Vendor,
    organization: Organization,
    pdf_bytes: bytes,
    filename: str,
) -> None:
    sender = _load("app.integrations.email_client", "send_email")
    if sender is None or not vendor.email:
        return
    try:
        await sender(
            to=vendor.email,
            subject=f"Purchase Order {po.po_number} · {organization.name}",
            body_text=(
                f"Dear {vendor.contact_name or vendor.company_name},\n\n"
                f"Please find attached purchase order {po.po_number} against RFQ {rfq.rfq_code} "
                f"for {rfq.item_name}. Kindly acknowledge receipt and confirm the delivery "
                f"schedule of {int(quote_delivery_days(po, rfq))} days.\n\n"
                f"Regards,\nProcurement Team · {organization.name}"
            ),
            attachments=[(filename, pdf_bytes, "application/pdf")],
        )
    except Exception:  # pragma: no cover - provider dependent
        logger.exception("po_email_failed po=%s", po.po_number)


def quote_delivery_days(po: PurchaseOrder, rfq: Rfq) -> int:  # noqa: ARG001 - signature symmetry
    quote = getattr(po, "winning_quote", None)
    if isinstance(quote, Quote):
        return int(quote.delivery_days)
    return max((rfq.deadline - date.today()).days, 1)


async def cancel_purchase_order(
    db: AsyncSession, *, po: PurchaseOrder, actor: User, reason: str | None
) -> PurchaseOrder:
    if po.status == PoStatus.CANCELLED:
        raise conflict("This purchase order is already cancelled", code="PO_ALREADY_CANCELLED")
    if po.status == PoStatus.ISSUED:
        raise conflict("An issued purchase order cannot be cancelled directly", code="PO_ALREADY_ISSUED")
    if actor.role.value not in APPROVER_ROLES:
        raise forbidden("Only ADMIN or APPROVER can cancel a purchase order", code="ROLE_FORBIDDEN")

    po.status = PoStatus.CANCELLED
    quote = (
        await db.execute(select(Quote).where(Quote.id == po.winning_quote_id, Quote.org_id == po.org_id))
    ).scalar_one_or_none()
    if quote is not None and quote.status == QuoteStatus.SELECTED:
        quote.status = QuoteStatus.PARSED
    rfq = (
        await db.execute(select(Rfq).where(Rfq.id == po.rfq_id, Rfq.org_id == po.org_id))
    ).scalar_one_or_none()
    if rfq is not None and rfq.status in {RfqStatus.PO_ISSUED, RfqStatus.APPROVED}:
        rfq.status = RfqStatus.UNDER_REVIEW

    await audit_quietly(
        db,
        org_id=po.org_id,
        user_id=actor.id,
        action=AuditAction.PO_CANCELLED,
        entity_type="purchase_order",
        entity_id=po.id,
        metadata={"po_number": po.po_number, "cancelled": True, "reason": reason},
    )
    await db.flush()
    return po


async def po_pdf_bytes(po: PurchaseOrder) -> tuple[bytes, str]:
    """Fetch the archived PDF (or re-render it) for download."""
    storage_reader = _load("app.storage.storage_service", "read_file")
    if po.pdf_storage_key and storage_reader is not None:
        try:
            return await storage_reader(po.pdf_storage_key), f"{po.po_number}.pdf"
        except Exception:
            logger.warning("po_pdf_storage_read_failed po=%s; falling back to re-render", po.po_number)

    generator = _load("app.pdf.po_generator", "generate_po_pdf")
    if generator is None:
        raise service_unavailable("PDF generation is unavailable", code="PDF_UNAVAILABLE")
    organization = getattr(po, "organization", None)
    if organization is None:
        raise service_unavailable("Purchase order organisation is unavailable", code="PDF_UNAVAILABLE")
    pdf_bytes, filename = await generator(
        po=po,
        rfq=getattr(po, "rfq", None),
        quote=getattr(po, "winning_quote", None),
        vendor=getattr(po, "vendor", None),
        organization=organization,
        approver_name=None,
    )
    return pdf_bytes, filename


def _load(module_path: str, attribute: str):
    try:
        return getattr(__import__(module_path, fromlist=[attribute]), attribute)
    except (ImportError, AttributeError):  # pragma: no cover - only during partial builds
        return None


async def count_pending(db: AsyncSession, org_id: uuid.UUID) -> int:
    return int(
        (
            await db.execute(
                select(func.count())
                .select_from(PurchaseOrder)
                .where(PurchaseOrder.org_id == org_id, PurchaseOrder.status == PoStatus.PENDING_APPROVAL)
            )
        ).scalar_one()
    )
