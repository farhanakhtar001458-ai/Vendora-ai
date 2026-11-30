"""Quote intake: manual entry, file upload (AI parsed) and text ingestion."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, File, Form, UploadFile, status
from sqlalchemy import func, select

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.enums import AuditAction, DispatchChannel, QuoteStatus
from app.models import Quote, Vendor
from app.schemas.common import ListEnvelope, page_bounds
from app.schemas.quote import (
    QuoteCreate,
    QuoteFileOut,
    QuoteIngestText,
    QuoteOut,
    QuoteStatusUpdate,
)
from app.services import scoring_service
from app.services.errors import bad_request, forbidden, service_unavailable
from app.services.quote_service import (
    create_manual_quote,
    get_quote_for_org,
    get_rfq_for_org,
    get_vendor_for_org,
    ingest_raw_quote,
    quote_to_out,
)
from app.services.rfq_service import audit_quietly

router = APIRouter(tags=["quotes"])

_BUYER_ROLES = {"ADMIN", "BUYER"}
_MANAGER_ROLES = {"ADMIN", "BUYER", "APPROVER"}


def _require_buyer(actor) -> None:  # noqa: ANN001 - User row
    if actor.role.value not in _BUYER_ROLES:
        raise forbidden("Only ADMIN or BUYER can record quotes", code="ROLE_FORBIDDEN")


@router.get("/rfqs/{rfq_id}/quotes", response_model=ListEnvelope[QuoteOut])
async def list_quotes(
    rfq_id: uuid.UUID,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    limit: int = 50,
    offset: int = 0,
) -> ListEnvelope[QuoteOut]:
    await get_rfq_for_org(db, org_id=organization.id, rfq_id=rfq_id)
    safe_limit, safe_offset = page_bounds(limit, offset)
    total = (
        await db.execute(
            select(func.count())
            .select_from(Quote)
            .where(Quote.rfq_id == rfq_id, Quote.org_id == organization.id)
        )
    ).scalar_one()
    rows = list(
        (
            await db.execute(
                select(Quote)
                .where(Quote.rfq_id == rfq_id, Quote.org_id == organization.id)
                .order_by(Quote.created_at.desc())
                .limit(safe_limit)
                .offset(safe_offset)
            )
        )
        .scalars()
        .all()
    )
    return ListEnvelope[QuoteOut](
        items=[QuoteOut(**quote_to_out(row)) for row in rows],
        total=int(total),
        limit=safe_limit,
        offset=safe_offset,
    )


@router.post("/rfqs/{rfq_id}/quotes", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
async def create_quote(
    rfq_id: uuid.UUID,
    payload: QuoteCreate,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> QuoteOut:
    _require_buyer(actor)
    rfq = await get_rfq_for_org(db, org_id=organization.id, rfq_id=rfq_id)
    vendor = await get_vendor_for_org(db, org_id=organization.id, vendor_id=payload.vendor_id)

    quote = await create_manual_quote(
        db,
        rfq=rfq,
        vendor=vendor,
        actor=actor,
        unit_price=payload.unit_price,
        gst_percent=payload.gst_percent,
        freight_cost=payload.freight_cost,
        credit_days=payload.credit_days,
        delivery_days=payload.delivery_days,
        validity_date=payload.validity_date,
        raw_text=payload.raw_text,
        source_channel=DispatchChannel.MANUAL,
    )
    await scoring_service.recalculate_rfq_scores(db, rfq)
    await db.commit()
    await db.refresh(quote)
    return QuoteOut(**quote_to_out(quote, vendor=vendor))


@router.post("/rfqs/{rfq_id}/quotes/upload", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
async def upload_quote(
    rfq_id: uuid.UUID,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
    vendor_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    note: str | None = Form(default=None),
) -> QuoteOut:
    """Upload a vendor quotation (PDF/XLSX/CSV/PNG/JPG) and parse it with AI."""
    _require_buyer(actor)
    rfq = await get_rfq_for_org(db, org_id=organization.id, rfq_id=rfq_id)
    vendor = await get_vendor_for_org(db, org_id=organization.id, vendor_id=vendor_id)

    content = await file.read()
    if not content:
        raise bad_request("The uploaded file is empty", code="EMPTY_FILE")

    quote = await ingest_raw_quote(
        db,
        rfq=rfq,
        vendor=vendor,
        organization=organization,
        actor=actor,
        file_bytes=content,
        file_name=file.filename or "quotation.pdf",
        content_type=file.content_type,
        source_channel=DispatchChannel.MANUAL,
    )
    if note:
        quote.raw_text = f"{quote.raw_text or ''}\n\nUploader note: {note}".strip()
    await scoring_service.recalculate_rfq_scores(db, rfq)
    await audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.QUOTE_UPLOADED,
        entity_type="quote",
        entity_id=quote.id,
        metadata={
            "rfq_code": rfq.rfq_code,
            "vendor": vendor.company_name,
            "file": file.filename,
            "size_bytes": len(content),
        },
    )
    await db.commit()
    await db.refresh(quote)
    return QuoteOut(**quote_to_out(quote, vendor=vendor))


@router.post("/quotes/ingest-text", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
async def ingest_text(
    payload: QuoteIngestText,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> QuoteOut:
    """Paste a WhatsApp/email reply and let the AI parser structure it."""
    _require_buyer(actor)
    rfq = await get_rfq_for_org(db, org_id=organization.id, rfq_id=payload.rfq_id)
    vendor = await get_vendor_for_org(db, org_id=organization.id, vendor_id=payload.vendor_id)

    quote = await ingest_raw_quote(
        db,
        rfq=rfq,
        vendor=vendor,
        organization=organization,
        actor=actor,
        raw_text=payload.raw_text,
        source_channel=payload.source_channel,
    )
    await scoring_service.recalculate_rfq_scores(db, rfq)
    await db.commit()
    await db.refresh(quote)
    return QuoteOut(**quote_to_out(quote, vendor=vendor))


@router.get("/quotes/{quote_id}", response_model=QuoteOut)
async def get_quote(
    quote_id: uuid.UUID, organization: CurrentOrg, _user: CurrentUser, db: DbSession
) -> QuoteOut:
    quote = await get_quote_for_org(db, org_id=organization.id, quote_id=quote_id)
    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == quote.vendor_id, Vendor.org_id == organization.id))
    ).scalar_one_or_none()
    return QuoteOut(**quote_to_out(quote, vendor=vendor))


@router.patch("/quotes/{quote_id}/status", response_model=QuoteOut)
async def set_quote_status(
    quote_id: uuid.UUID,
    payload: QuoteStatusUpdate,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> QuoteOut:
    _require_buyer(actor)
    quote = await get_quote_for_org(db, org_id=organization.id, quote_id=quote_id)
    previous = quote.status
    quote.status = payload.status
    if payload.status == QuoteStatus.SELECTED:
        siblings = list(
            (
                await db.execute(
                    select(Quote).where(
                        Quote.rfq_id == quote.rfq_id,
                        Quote.org_id == organization.id,
                        Quote.id != quote.id,
                        Quote.status == QuoteStatus.SELECTED,
                    )
                )
            )
            .scalars()
            .all()
        )
        for sibling in siblings:
            sibling.status = QuoteStatus.SHORTLISTED
    if payload.status == QuoteStatus.REJECTED:
        await audit_quietly(
            db,
            org_id=organization.id,
            user_id=actor.id,
            action=AuditAction.QUOTE_REJECTED,
            entity_type="quote",
            entity_id=quote.id,
            metadata={"previous_status": previous.value},
        )
    await db.commit()
    await db.refresh(quote)
    vendor = (
        await db.execute(select(Vendor).where(Vendor.id == quote.vendor_id, Vendor.org_id == organization.id))
    ).scalar_one_or_none()
    return QuoteOut(**quote_to_out(quote, vendor=vendor))


@router.get("/quotes/{quote_id}/file", response_model=QuoteFileOut)
async def quote_file(
    quote_id: uuid.UUID, organization: CurrentOrg, _user: CurrentUser, db: DbSession
) -> QuoteFileOut:
    quote = await get_quote_for_org(db, org_id=organization.id, quote_id=quote_id)
    if not quote.raw_file_key:
        raise bad_request("This quote has no attached document", code="NO_ATTACHMENT")

    storage = _load_storage()
    if storage is None:
        raise service_unavailable("Document storage is not configured", code="STORAGE_UNAVAILABLE")
    url = await storage.get_download_url(quote.raw_file_key, filename=quote.raw_file_name)
    return QuoteFileOut(
        download_url=url,
        expires_in=int(getattr(storage, "PRESIGN_EXPIRES_SECONDS", 3600)),
        storage_backend=storage.storage_backend(),
    )


def _load_storage():
    try:
        from app.storage import storage_service

        return storage_service
    except ImportError:  # pragma: no cover - only during partial builds
        return None


__all__ = ["router"]
