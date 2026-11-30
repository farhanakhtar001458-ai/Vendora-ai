"""Purchase orders: create from a quote, approve & issue, download, cancel, export."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, status
from fastapi.responses import Response
from sqlalchemy import func, or_, select

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.enums import AuditAction, PoStatus
from app.models import Organization, PurchaseOrder, Quote, Rfq, User, Vendor
from app.schemas.common import ListEnvelope, page_bounds
from app.schemas.purchase_order import (
    ApproveRequest,
    PoCancelRequest,
    PoPdfOut,
    PoQuoteOut,
    PoRfqOut,
    PoVendorOut,
    PurchaseOrderCreate,
    PurchaseOrderDetailOut,
    PurchaseOrderOut,
)
from app.services.costing import landed_cost_breakdown
from app.services.errors import bad_request, forbidden, service_unavailable
from app.services.purchase_order_service import (
    approve_purchase_order,
    cancel_purchase_order,
    create_purchase_order,
    get_purchase_order_for_org,
    po_pdf_bytes,
    po_to_out,
)
from app.services.quote_service import get_quote_for_org, get_rfq_for_org

router = APIRouter(prefix="/purchase-orders", tags=["purchase-orders"])


async def _hydrate(db, po: PurchaseOrder) -> dict:  # noqa: ANN001
    rfq = (await db.execute(select(Rfq).where(Rfq.id == po.rfq_id))).scalar_one_or_none()
    vendor = (await db.execute(select(Vendor).where(Vendor.id == po.vendor_id))).scalar_one_or_none()
    approver = (
        (await db.execute(select(User).where(User.id == po.approved_by))).scalar_one_or_none()
        if po.approved_by
        else None
    )
    return po_to_out(po, rfq=rfq, vendor=vendor, approver=approver)


@router.post("", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
async def create_po(
    payload: PurchaseOrderCreate,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> PurchaseOrderOut:
    if actor.role.value not in {"ADMIN", "BUYER"}:
        raise forbidden("Only ADMIN or BUYER can raise a purchase order", code="ROLE_FORBIDDEN")
    rfq = await get_rfq_for_org(db, org_id=organization.id, rfq_id=payload.rfq_id)
    quote = await get_quote_for_org(db, org_id=organization.id, quote_id=payload.quote_id)

    po = await create_purchase_order(db, rfq=rfq, quote=quote, actor=actor, notes=payload.notes)
    await db.commit()
    await db.refresh(po)
    return PurchaseOrderOut(**await _hydrate(db, po))


@router.get("", response_model=ListEnvelope[PurchaseOrderOut])
async def list_pos(
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    status_filter: PoStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = 50,
    offset: int = 0,
) -> ListEnvelope[PurchaseOrderOut]:
    safe_limit, safe_offset = page_bounds(limit, offset)
    conditions = [PurchaseOrder.org_id == organization.id]
    if status_filter is not None:
        conditions.append(PurchaseOrder.status == status_filter)
    if search:
        term = f"%{search.strip().lower()}%"
        vendor_ids = select(Vendor.id).where(
            Vendor.org_id == organization.id, func.lower(Vendor.company_name).like(term)
        )
        rfq_ids = select(Rfq.id).where(Rfq.org_id == organization.id, func.lower(Rfq.rfq_code).like(term))
        conditions.append(
            or_(
                func.lower(PurchaseOrder.po_number).like(term),
                PurchaseOrder.vendor_id.in_(vendor_ids),
                PurchaseOrder.rfq_id.in_(rfq_ids),
            )
        )

    total = (
        await db.execute(select(func.count()).select_from(PurchaseOrder).where(*conditions))
    ).scalar_one()
    rows = list(
        (
            await db.execute(
                select(PurchaseOrder)
                .where(*conditions)
                .order_by(PurchaseOrder.created_at.desc())
                .limit(safe_limit)
                .offset(safe_offset)
            )
        )
        .scalars()
        .all()
    )
    items = [PurchaseOrderOut(**await _hydrate(db, row)) for row in rows]
    return ListEnvelope[PurchaseOrderOut](items=items, total=int(total), limit=safe_limit, offset=safe_offset)


@router.get("/export")
async def export_pos(
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    format: str = Query(default="csv", pattern="^(csv|xlsx)$"),
):
    from app.services.export_service import export_purchase_orders

    rows = list(
        (
            await db.execute(
                select(PurchaseOrder)
                .where(PurchaseOrder.org_id == organization.id)
                .order_by(PurchaseOrder.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    payload = [await _hydrate(db, row) for row in rows]
    content, filename, media_type = export_purchase_orders(
        payload,
        fmt=format,
        currency=organization.currency,  # type: ignore[arg-type]
    )
    from app.services.rfq_service import audit_quietly

    await audit_quietly(
        db,
        org_id=organization.id,
        user_id=_user.id,
        action=AuditAction.EXPORT_REQUESTED,
        entity_type="purchase_order",
        entity_id=None,
        metadata={"count": len(payload), "format": format},
    )
    await db.commit()
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{po_id}", response_model=PurchaseOrderDetailOut)
async def get_po(
    po_id: uuid.UUID, organization: CurrentOrg, _user: CurrentUser, db: DbSession
) -> PurchaseOrderDetailOut:
    po = await get_purchase_order_for_org(db, org_id=organization.id, po_id=po_id)
    quote = (await db.execute(select(Quote).where(Quote.id == po.winning_quote_id))).scalar_one_or_none()
    vendor = (await db.execute(select(Vendor).where(Vendor.id == po.vendor_id))).scalar_one_or_none()
    rfq = (await db.execute(select(Rfq).where(Rfq.id == po.rfq_id))).scalar_one_or_none()
    breakdown = (
        landed_cost_breakdown(
            unit_price=quote.unit_price,
            quantity=quote.quantity,
            freight_cost=quote.freight_cost,
            gst_percent=quote.gst_percent,
        )
        if quote
        else None
    )
    return PurchaseOrderDetailOut(
        po=PurchaseOrderOut(**await _hydrate(db, po)),
        quote=PoQuoteOut(
            id=str(quote.id),
            vendor_id=str(quote.vendor_id),
            vendor_name=vendor.company_name if vendor else "",
            unit_price=float(quote.unit_price),
            gst_percent=float(quote.gst_percent),
            freight_cost=float(quote.freight_cost),
            subtotal=float(breakdown.subtotal if breakdown else 0),
            gst_amount=float(breakdown.gst_amount if breakdown else 0),
            total_landed_cost=float(quote.total_landed_cost),
            credit_days=quote.credit_days,
            delivery_days=quote.delivery_days,
            validity_date=quote.validity_date.isoformat() if quote.validity_date else None,
            ai_score=float(quote.ai_score),
            confidence_score=float(quote.confidence_score),
            raw_file_name=quote.raw_file_name,
        )
        if quote
        else PoQuoteOut(
            id="",
            vendor_id=str(po.vendor_id),
            vendor_name=vendor.company_name if vendor else "",
            unit_price=0,
            gst_percent=0,
            freight_cost=0,
            subtotal=0,
            gst_amount=0,
            total_landed_cost=0,
            credit_days=0,
            delivery_days=0,
            ai_score=0,
            confidence_score=0,
        ),
        vendor=(
            PoVendorOut(
                id=str(vendor.id),
                company_name=vendor.company_name,
                contact_name=vendor.contact_name,
                email=vendor.email,
                whatsapp_number=vendor.whatsapp_number,
                gstin=vendor.gstin,
                city=vendor.city,
                category=vendor.category,
                rating=float(vendor.rating),
            )
            if vendor
            else PoVendorOut(id="", company_name="", rating=0.0)
        ),
        rfq=(
            PoRfqOut(
                id=str(rfq.id),
                rfq_code=rfq.rfq_code,
                title=rfq.title,
                item_name=rfq.item_name,
                quantity=float(rfq.quantity),
                unit=rfq.unit,
                deadline=rfq.deadline.isoformat(),
                specs=rfq.specs,
            )
            if rfq
            else PoRfqOut(id="", rfq_code="", title="", item_name="", quantity=0.0, unit="", deadline="")
        ),
    )


@router.post("/{po_id}/approve", response_model=PurchaseOrderOut)
async def approve(
    po_id: uuid.UUID,
    payload: ApproveRequest,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> PurchaseOrderOut:
    if not payload.confirm:
        raise bad_request(
            "Approval must be explicitly confirmed (confirm: true)", code="CONFIRMATION_REQUIRED"
        )
    po = await get_purchase_order_for_org(db, org_id=organization.id, po_id=po_id)
    approved = await approve_purchase_order(db, po=po, actor=actor, organization=organization)
    await db.commit()
    await db.refresh(approved)
    return PurchaseOrderOut(**await _hydrate(db, approved))


@router.post("/{po_id}/cancel", response_model=PurchaseOrderOut)
async def cancel(
    po_id: uuid.UUID,
    payload: PoCancelRequest,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> PurchaseOrderOut:
    po = await get_purchase_order_for_org(db, org_id=organization.id, po_id=po_id)
    cancelled = await cancel_purchase_order(db, po=po, actor=actor, reason=payload.reason)
    await db.commit()
    await db.refresh(cancelled)
    return PurchaseOrderOut(**await _hydrate(db, cancelled))


@router.get("/{po_id}/pdf", response_model=PoPdfOut)
async def pdf_url(po_id: uuid.UUID, organization: CurrentOrg, _user: CurrentUser, db: DbSession) -> PoPdfOut:
    po = await get_purchase_order_for_org(db, org_id=organization.id, po_id=po_id)
    if not po.pdf_storage_key:
        raise bad_request("The PO PDF has not been generated yet", code="PDF_NOT_READY")
    storage = _load_storage()
    if storage is None:
        raise service_unavailable("Document storage is not configured", code="STORAGE_UNAVAILABLE")
    filename = f"{po.po_number}.pdf"
    url = await storage.get_download_url(po.pdf_storage_key, filename=filename)
    return PoPdfOut(
        download_url=url,
        expires_in=int(getattr(storage, "PRESIGN_EXPIRES_SECONDS", 3600)),
        storage_backend=storage.storage_backend(),
        filename=filename,
    )


@router.get("/{po_id}/download")
async def download_pdf(po_id: uuid.UUID, organization: CurrentOrg, _user: CurrentUser, db: DbSession):
    po = await get_purchase_order_for_org(db, org_id=organization.id, po_id=po_id)
    if not po.pdf_storage_key:
        raise bad_request("The PO PDF has not been generated yet", code="PDF_NOT_READY")
    organization_row = (
        await db.execute(select(Organization).where(Organization.id == organization.id))
    ).scalar_one()
    rfq = (await db.execute(select(Rfq).where(Rfq.id == po.rfq_id))).scalar_one_or_none()
    quote = (await db.execute(select(Quote).where(Quote.id == po.winning_quote_id))).scalar_one_or_none()
    vendor = (await db.execute(select(Vendor).where(Vendor.id == po.vendor_id))).scalar_one_or_none()
    po.organization = organization_row
    if rfq is not None:
        po.rfq = rfq
    if quote is not None:
        po.winning_quote = quote
    if vendor is not None:
        po.vendor = vendor
    pdf_bytes, filename = await po_pdf_bytes(po)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _load_storage():
    try:
        from app.storage import storage_service

        return storage_service
    except ImportError:  # pragma: no cover - only during partial builds
        return None


__all__ = ["router"]
