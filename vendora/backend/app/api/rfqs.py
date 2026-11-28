"""RFQ lifecycle: create, dispatch, review, compare, negotiate, export."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Query, Request, status
from sqlalchemy import func, or_, select

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.enums import AuditAction, DispatchChannel, DispatchStatus, QuoteStatus, RfqStatus
from app.models import Organization, Quote, Rfq, RfqVendor, User, Vendor
from app.schemas.common import ListEnvelope, page_bounds
from app.schemas.rfq import (
    CancelRequest,
    ComparisonOut,
    DispatchRequest,
    DispatchResponse,
    NegotiationDraftOut,
    NegotiationDraftRequest,
    NegotiationDraftResponse,
    RfqCreate,
    RfqDetailOut,
    RfqOut,
    RfqUpdate,
)
from app.services import rfq_service, scoring_service
from app.services.errors import bad_request, conflict, forbidden, not_found
from app.services.quote_service import (
    lowest_landed_costs,
    quote_counts_by_rfq,
    quote_to_out,
)

router = APIRouter(prefix="/rfqs", tags=["rfqs"])

_BUYER_ROLES = {"ADMIN", "BUYER"}
_EDITABLE_STATUSES = {
    RfqStatus.DRAFT,
    RfqStatus.DISPATCHED,
    RfqStatus.COLLECTING_QUOTES,
    RfqStatus.UNDER_REVIEW,
    RfqStatus.NEGOTIATING,
}


def _require_buyer(actor: User) -> None:
    if actor.role.value not in _BUYER_ROLES:
        raise forbidden(
            "Only ADMIN or BUYER can create or modify RFQs", code="ROLE_FORBIDDEN"
        )


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


async def _load_rfq(db, *, org_id: uuid.UUID, rfq_id: uuid.UUID) -> Rfq:  # noqa: ANN001
    rfq = (
        await db.execute(select(Rfq).where(Rfq.id == rfq_id, Rfq.org_id == org_id))
    ).scalar_one_or_none()
    if rfq is None:
        raise not_found("RFQ", code="RFQ_NOT_FOUND")
    return rfq


async def _rfq_out(db, rfq: Rfq, currency: str) -> RfqOut:  # noqa: ANN001
    vendor_count = (
        await db.execute(
            select(func.count()).select_from(RfqVendor).where(RfqVendor.rfq_id == rfq.id)
        )
    ).scalar_one()
    quotes = (
        await db.execute(
            select(func.count(), func.min(Quote.total_landed_cost))
            .select_from(Quote)
            .where(Quote.rfq_id == rfq.id, Quote.status != QuoteStatus.REJECTED)
        )
    ).one()
    creator = (
        await db.execute(select(User.full_name).where(User.id == rfq.created_by))
    ).scalar_one_or_none()
    return rfq_service.build_rfq_out(
        rfq,
        vendor_count=int(vendor_count),
        quote_count=int(quotes[0] or 0),
        lowest_landed_cost=quotes[1],
        currency=currency,
        created_by_name=creator,
    )


@router.post("", response_model=RfqOut, status_code=status.HTTP_201_CREATED)
async def create_rfq(
    payload: RfqCreate,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> RfqOut:
    _require_buyer(actor)
    if payload.deadline < date.today():
        raise bad_request("Deadline cannot be in the past", code="DEADLINE_IN_PAST")

    vendors = await rfq_service.ensure_vendor_ids(db, organization.id, payload.vendor_ids)

    rfq = Rfq(
        org_id=organization.id,
        created_by=actor.id,
        rfq_code=await rfq_service.next_rfq_code(db, organization.id),
        title=payload.title.strip(),
        item_name=payload.item_name.strip(),
        quantity=payload.quantity,
        unit=payload.unit,
        specs=payload.specs,
        target_budget=payload.target_budget,
        deadline=payload.deadline,
        status=RfqStatus.DRAFT,
    )
    db.add(rfq)
    await db.flush()

    links = [
        RfqVendor(
            org_id=organization.id,
            rfq_id=rfq.id,
            vendor_id=vendor.id,
            dispatch_channel=payload.channels,
            dispatch_status=DispatchStatus.PENDING,
        )
        for vendor in vendors
    ]
    db.add_all(links)
    await db.flush()

    await rfq_service.audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.RFQ_CREATED,
        entity_type="rfq",
        entity_id=rfq.id,
        metadata={
            "rfq_code": rfq.rfq_code,
            "title": rfq.title,
            "vendors": len(links),
            "deadline": str(rfq.deadline),
            "target_budget": float(rfq.target_budget) if rfq.target_budget is not None else None,
        },
        ip_address=_client_ip(request),
    )

    if payload.dispatch_now:
        await _dispatch(db, organization=organization, rfq=rfq, links=links, actor=actor,
                        channels=payload.channels, ip_address=_client_ip(request))

    await db.commit()
    await db.refresh(rfq)
    return await _rfq_out(db, rfq, organization.currency)


@router.get("", response_model=ListEnvelope[RfqOut])
async def list_rfqs(
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    status_filter: RfqStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    vendor_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ListEnvelope[RfqOut]:
    safe_limit, safe_offset = page_bounds(limit, offset)
    conditions = [Rfq.org_id == organization.id]
    if status_filter is not None:
        conditions.append(Rfq.status == status_filter)
    if search:
        term = f"%{search.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(Rfq.rfq_code).like(term),
                func.lower(Rfq.title).like(term),
                func.lower(Rfq.item_name).like(term),
            )
        )
    if vendor_id is not None:
        conditions.append(
            Rfq.id.in_(
                select(RfqVendor.rfq_id).where(
                    RfqVendor.org_id == organization.id, RfqVendor.vendor_id == vendor_id
                )
            )
        )

    total = (
        await db.execute(select(func.count()).select_from(Rfq).where(*conditions))
    ).scalar_one()
    rows = (
        (
            await db.execute(
                select(Rfq)
                .where(*conditions)
                .order_by(Rfq.created_at.desc())
                .limit(safe_limit)
                .offset(safe_offset)
            )
        )
        .scalars()
        .all()
    )

    counts = await quote_counts_by_rfq(db, org_id=organization.id)
    lowest = await lowest_landed_costs(db, org_id=organization.id)
    vendor_counts = dict(
        (
            await db.execute(
                select(RfqVendor.rfq_id, func.count())
                .where(RfqVendor.org_id == organization.id)
                .group_by(RfqVendor.rfq_id)
            )
        ).all()
    )
    creator_names = dict(
        (await db.execute(select(User.id, User.full_name).where(User.org_id == organization.id))).all()
    )

    items = [
        rfq_service.build_rfq_out(
            row,
            vendor_count=int(vendor_counts.get(row.id, 0)),
            quote_count=int(counts.get(row.id, 0)),
            lowest_landed_cost=lowest.get(row.id),
            currency=organization.currency,
            created_by_name=creator_names.get(row.created_by),
        )
        for row in rows
    ]
    return ListEnvelope[RfqOut](items=items, total=int(total), limit=safe_limit, offset=safe_offset)


@router.get("/{rfq_id}", response_model=RfqDetailOut)
async def get_rfq(
    rfq_id: uuid.UUID,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
) -> RfqDetailOut:
    rfq = await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    links = list(
        (
            await db.execute(
                select(RfqVendor)
                .where(RfqVendor.rfq_id == rfq.id)
                .order_by(RfqVendor.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    quotes = list(
        (
            await db.execute(
                select(Quote).where(Quote.rfq_id == rfq.id).order_by(Quote.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    await scoring_service.recalculate_rfq_scores(db, rfq, quotes)
    await db.commit()

    return RfqDetailOut(
        rfq=await _rfq_out(db, rfq, organization.currency),
        vendors=[rfq_service.build_rfq_vendor_out(link) for link in links],
        quotes=[quote_to_out(quote) for quote in quotes],
    )


@router.patch("/{rfq_id}", response_model=RfqOut)
async def update_rfq(
    rfq_id: uuid.UUID,
    payload: RfqUpdate,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> RfqOut:
    _require_buyer(actor)
    rfq = await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    if rfq.status not in _EDITABLE_STATUSES:
        raise conflict(
            f"RFQ in {rfq.status.value} state can no longer be edited", code="RFQ_LOCKED"
        )

    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    vendor_ids = changes.pop("vendor_ids", None)
    channels = changes.pop("channels", None)
    if "deadline" in changes and changes["deadline"] < date.today():
        raise bad_request("Deadline cannot be in the past", code="DEADLINE_IN_PAST")

    for field, value in changes.items():
        setattr(rfq, field, value)

    if vendor_ids is not None:
        vendors = await rfq_service.ensure_vendor_ids(db, organization.id, vendor_ids)
        existing = {
            link.vendor_id: link
            for link in (
                await db.execute(select(RfqVendor).where(RfqVendor.rfq_id == rfq.id))
            )
            .scalars()
            .all()
        }
        for vendor in vendors:
            if vendor.id not in existing:
                db.add(
                    RfqVendor(
                        org_id=organization.id,
                        rfq_id=rfq.id,
                        vendor_id=vendor.id,
                        dispatch_channel=channels or DispatchChannel.BOTH,
                        dispatch_status=DispatchStatus.PENDING,
                    )
                )
        for vendor_id, link in existing.items():
            if vendor_id not in {v.id for v in vendors}:
                await db.delete(link)

    if channels is not None:
        for link in (
            (await db.execute(select(RfqVendor).where(RfqVendor.rfq_id == rfq.id))).scalars().all()
        ):
            if link.dispatch_status == DispatchStatus.PENDING:
                link.dispatch_channel = channels

    await rfq_service.audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.RFQ_CREATED,
        entity_type="rfq",
        entity_id=rfq.id,
        metadata={"rfq_code": rfq.rfq_code, "updated_fields": sorted(changes)},
    )
    await db.commit()
    await db.refresh(rfq)
    return await _rfq_out(db, rfq, organization.currency)


@router.post("/{rfq_id}/dispatch", response_model=DispatchResponse)
async def dispatch_rfq(
    rfq_id: uuid.UUID,
    payload: DispatchRequest,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> DispatchResponse:
    _require_buyer(actor)
    rfq = await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    if rfq.status in {RfqStatus.CANCELLED, RfqStatus.CLOSED, RfqStatus.PO_ISSUED}:
        raise conflict("This RFQ can no longer be dispatched", code="RFQ_CLOSED")

    links = list(
        (
            await db.execute(select(RfqVendor).where(RfqVendor.rfq_id == rfq.id))
        )
        .scalars()
        .all()
    )
    if payload.vendor_ids:
        wanted = set(payload.vendor_ids)
        links = [link for link in links if link.vendor_id in wanted]
        if not links:
            raise bad_request("None of the selected vendors are on this RFQ", code="NO_VENDORS")

    results = await _dispatch(
        db,
        organization=organization,
        rfq=rfq,
        links=links,
        actor=actor,
        channels=payload.channels,
        ip_address=_client_ip(request),
    )
    await db.commit()
    await db.refresh(rfq)
    return DispatchResponse(
        rfq=await _rfq_out(db, rfq, organization.currency),
        dispatched=results,
    )


async def _dispatch(
    db,  # noqa: ANN001
    *,
    organization: Organization,
    rfq: Rfq,
    links: list[RfqVendor],
    actor: User,
    channels: DispatchChannel | None,
    ip_address: str | None,
) -> list[dict]:
    """Dispatch an RFQ over the requested channels and record the outcome."""
    results: list[dict] = []
    any_sent = False

    orchestrator = _load_orchestrator()
    if orchestrator is not None:
        results = await orchestrator.dispatch_rfq(
            db,
            rfq=rfq,
            rfq_vendors=links,
            organization=organization,
            channels=channels,
            actor=actor,
        )
        any_sent = any(item["status"] == DispatchStatus.SENT.value for item in results)
    else:
        results = await _dispatch_directly(
            db, organization=organization, rfq=rfq, links=links, channels=channels
        )
        any_sent = any(item["status"] == DispatchStatus.SENT.value for item in results)

    if any_sent:
        rfq.dispatched_at = rfq_service.utc_now()
        if rfq.status == RfqStatus.DRAFT:
            rfq.status = RfqStatus.DISPATCHED

    await rfq_service.audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.RFQ_DISPATCHED,
        entity_type="rfq",
        entity_id=rfq.id,
        metadata={
            "rfq_code": rfq.rfq_code,
            "vendors": len(links),
            "channels": (channels.value if channels else "PER_VENDOR"),
            "sent": sum(1 for item in results if item["status"] == DispatchStatus.SENT.value),
        },
        ip_address=ip_address,
    )
    return results


async def _dispatch_directly(
    db,  # noqa: ANN001
    *,
    organization: Organization,
    rfq: Rfq,
    links: list[RfqVendor],
    channels: DispatchChannel | None,
) -> list[dict]:
    """Fallback dispatcher used until the orchestration service is wired in."""
    email_client = _load_module("app.integrations.email_client")
    whatsapp_client = _load_module("app.integrations.whatsapp_client")
    results: list[dict] = []

    vendor_ids = [link.vendor_id for link in links]
    vendors_by_id = {
        vendor.id: vendor
        for vendor in (
            await db.execute(
                select(Vendor).where(Vendor.org_id == organization.id, Vendor.id.in_(vendor_ids))
            )
        )
        .scalars()
        .all()
    }
    for link in links:
        vendor = vendors_by_id.get(link.vendor_id)
        if vendor is None:  # pragma: no cover - FK guarantees existence
            continue
        channel = channels or link.dispatch_channel
        transports = rfq_service.channel_list(channel)
        reference: str | None = None
        error: str | None = None

        for transport in transports:
            try:
                if transport == DispatchChannel.EMAIL and vendor.email:
                    if email_client is None:
                        raise RuntimeError("Email dispatch is not configured")
                    subject, text, html = _dispatch_message(organization, rfq, vendor)
                    result = await email_client.send_email(
                        to=vendor.email, subject=subject, body_text=text, body_html=html
                    )
                    if not result.ok:
                        raise RuntimeError(result.error or "Email provider rejected the message")
                    reference = result.reference
                elif transport == DispatchChannel.WHATSAPP and vendor.whatsapp_number:
                    if whatsapp_client is None:
                        raise RuntimeError("WhatsApp dispatch is not configured")
                    result = await whatsapp_client.send_whatsapp(
                        to=vendor.whatsapp_number,
                        body_text=_dispatch_whatsapp_text(organization, rfq),
                    )
                    if not result.ok:
                        raise RuntimeError(result.error or "WhatsApp provider rejected the message")
                    reference = result.reference
                else:
                    continue
            except Exception as exc:  # pragma: no cover - provider dependent
                error = str(exc)[:300]

        await rfq_service.mark_dispatched(
            link, channel=channel, reference=reference, error=error
        )
        results.append(
            {
                "vendor_id": link.vendor_id,
                "channel": channel.value,
                "status": link.dispatch_status.value,
                "reference": reference,
                "error": error,
            }
        )
    await db.flush()
    return results


def _dispatch_message(organization: Organization, rfq: Rfq, vendor: Vendor) -> tuple[str, str, str]:
    subject = f"RFQ {rfq.rfq_code} · {rfq.item_name} · {float(rfq.quantity):,.0f} {rfq.unit}"
    deadline = rfq.deadline.strftime("%d %b %Y")
    text = (
        f"Hello {vendor.contact_name or vendor.company_name},\n\n"
        f"{organization.name} invites your quotation for the requirement below.\n\n"
        f"RFQ reference: {rfq.rfq_code}\n"
        f"Item: {rfq.item_name}\n"
        f"Quantity: {float(rfq.quantity):,.2f} {rfq.unit}\n"
        f"Delivery deadline: {deadline}\n"
        f"Specifications: {rfq.specs or 'As per standard grade'}\n\n"
        f"Please reply to this email with your unit price, GST %, freight, credit period "
        f"and delivery lead time. Quote against RFQ {rfq.rfq_code} in the subject line.\n\n"
        f"Regards,\nProcurement team · {organization.name}\nPowered by Vendora"
    )
    html = (
        f"<div style=\"font-family:Inter,Arial,sans-serif;color:#0F172A;max-width:560px\">"
        f"<p style=\"font-size:13px;color:#475569;margin:0 0 4px\">{organization.name}</p>"
        f"<h2 style=\"font-size:18px;margin:0 0 16px\">Request for quotation</h2>"
        f"<table style=\"border:1px solid #E2E8F0;border-radius:8px;width:100%;border-collapse:collapse\">"
        f"<tr><td style=\"padding:8px 12px;color:#475569;font-size:12px\">RFQ</td>"
        f"<td style=\"padding:8px 12px;font-family:'JetBrains Mono',monospace\">{rfq.rfq_code}</td></tr>"
        f"<tr><td style=\"padding:8px 12px;color:#475569;font-size:12px\">Item</td>"
        f"<td style=\"padding:8px 12px\">{rfq.item_name}</td></tr>"
        f"<tr><td style=\"padding:8px 12px;color:#475569;font-size:12px\">Quantity</td>"
        f"<td style=\"padding:8px 12px\">{float(rfq.quantity):,.2f} {rfq.unit}</td></tr>"
        f"<tr><td style=\"padding:8px 12px;color:#475569;font-size:12px\">Deadline</td>"
        f"<td style=\"padding:8px 12px\">{deadline}</td></tr></table>"
        f"<p style=\"font-size:13px;line-height:22px\">Reply with unit price, GST %, freight, "
        f"credit period and delivery lead time, quoting <strong>{rfq.rfq_code}</strong>.</p>"
        f"<p style=\"font-size:11px;color:#94A3B8\">Generated via Vendora</p></div>"
    )
    return subject, text, html


def _dispatch_whatsapp_text(organization: Organization, rfq: Rfq) -> str:
    return (
        f"*RFQ {rfq.rfq_code}* · {organization.name}\n"
        f"{rfq.item_name}\n"
        f"Qty: {float(rfq.quantity):,.2f} {rfq.unit}\n"
        f"Deadline: {rfq.deadline.strftime('%d %b %Y')}\n"
        f"Please share unit price, GST %, freight, credit days and delivery time. "
        f"Quote ref: {rfq.rfq_code}"
    )


def _load_orchestrator():
    try:
        from app.services import orchestration_service

        if hasattr(orchestration_service, "dispatch_rfq"):
            return orchestration_service
    except ImportError:  # pragma: no cover - only during partial builds
        return None
    return None


def _load_module(path: str):
    try:
        module_name, _, attribute = path.rpartition(".")
        module = __import__(module_name, fromlist=[attribute])
        return module
    except ImportError:  # pragma: no cover - only during partial builds
        return None


@router.post("/{rfq_id}/cancel", response_model=RfqOut)
async def cancel_rfq(
    rfq_id: uuid.UUID,
    payload: CancelRequest,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> RfqOut:
    _require_buyer(actor)
    rfq = await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    if rfq.status == RfqStatus.PO_ISSUED:
        raise conflict("A purchase order is already issued for this RFQ", code="PO_ALREADY_ISSUED")
    rfq.status = RfqStatus.CANCELLED
    rfq.closed_at = rfq_service.utc_now()
    await rfq_service.audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.RFQ_CANCELLED,
        entity_type="rfq",
        entity_id=rfq.id,
        metadata={"rfq_code": rfq.rfq_code, "reason": payload.reason},
    )
    await db.commit()
    await db.refresh(rfq)
    return await _rfq_out(db, rfq, organization.currency)


@router.get("/{rfq_id}/comparison", response_model=ComparisonOut)
async def get_comparison(
    rfq_id: uuid.UUID,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
) -> ComparisonOut:
    rfq = await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    quotes = list(
        (
            await db.execute(
                select(Quote).where(Quote.rfq_id == rfq.id).order_by(Quote.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    await scoring_service.recalculate_rfq_scores(db, rfq, quotes)
    creator = (
        await db.execute(select(User.full_name).where(User.id == rfq.created_by))
    ).scalar_one_or_none()
    comparison = scoring_service.build_comparison_payload(
        rfq, quotes, currency=organization.currency, created_by_name=creator
    )
    await db.commit()
    return comparison


@router.get("/{rfq_id}/export")
async def export_rfq(
    rfq_id: uuid.UUID,
    request: Request,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    format: str = Query(default="csv", pattern="^(csv|xlsx)$"),
):
    from fastapi.responses import Response

    from app.services.export_service import export_rfq_comparison

    rfq = await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    quotes = list(
        (
            await db.execute(select(Quote).where(Quote.rfq_id == rfq.id).order_by(Quote.created_at.asc()))
        )
        .scalars()
        .all()
    )
    creator = (
        await db.execute(select(User.full_name).where(User.id == rfq.created_by))
    ).scalar_one_or_none()
    comparison = scoring_service.build_comparison_payload(
        rfq, quotes, currency=organization.currency, created_by_name=creator
    )
    payload, filename, media_type = export_rfq_comparison(comparison, fmt=format)  # type: ignore[arg-type]
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{rfq_id}/negotiations", response_model=ListEnvelope[NegotiationDraftOut])
async def list_negotiations(
    rfq_id: uuid.UUID,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    limit: int = 50,
    offset: int = 0,
) -> ListEnvelope[NegotiationDraftOut]:
    from app.models import NegotiationDraft

    await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    safe_limit, safe_offset = page_bounds(limit, offset)
    total = (
        await db.execute(
            select(func.count())
            .select_from(NegotiationDraft)
            .where(NegotiationDraft.rfq_id == rfq_id, NegotiationDraft.org_id == organization.id)
        )
    ).scalar_one()
    rows = (
        (
            await db.execute(
                select(NegotiationDraft)
                .where(NegotiationDraft.rfq_id == rfq_id, NegotiationDraft.org_id == organization.id)
                .order_by(NegotiationDraft.created_at.desc())
                .limit(safe_limit)
                .offset(safe_offset)
            )
        )
        .scalars()
        .all()
    )
    from app.api.negotiations import draft_to_out

    return ListEnvelope[NegotiationDraftOut](
        items=[draft_to_out(row) for row in rows],
        total=int(total),
        limit=safe_limit,
        offset=safe_offset,
    )


@router.post("/{rfq_id}/negotiations/draft", response_model=NegotiationDraftResponse)
async def draft_negotiations(
    rfq_id: uuid.UUID,
    payload: NegotiationDraftRequest,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> NegotiationDraftResponse:
    _require_buyer(actor)
    rfq = await _load_rfq(db, org_id=organization.id, rfq_id=rfq_id)
    if rfq.status in {RfqStatus.CANCELLED, RfqStatus.CLOSED, RfqStatus.PO_ISSUED}:
        raise conflict("This RFQ is closed for negotiation", code="RFQ_CLOSED")

    orchestrator = _load_orchestrator()
    if orchestrator is not None and hasattr(orchestrator, "generate_negotiation_drafts"):
        drafts = await orchestrator.generate_negotiation_drafts(
            db,
            rfq=rfq,
            organization=organization,
            actor=actor,
            tone=payload.tone,
            top_n=payload.top_n,
            quote_ids=payload.quote_ids,
        )
    else:
        from app.services.negotiation_service import generate_drafts_directly

        drafts = await generate_drafts_directly(
            db,
            rfq=rfq,
            organization=organization,
            actor=actor,
            tone=payload.tone,
            top_n=payload.top_n,
            quote_ids=payload.quote_ids,
        )

    await rfq_service.audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.NEGOTIATION_DRAFTED,
        entity_type="rfq",
        entity_id=rfq.id,
        metadata={"rfq_code": rfq.rfq_code, "drafts": len(drafts), "tone": payload.tone},
        ip_address=_client_ip(request),
    )
    await db.commit()

    from app.api.negotiations import draft_to_out

    return NegotiationDraftResponse(drafts=[draft_to_out(row) for row in drafts])


__all__ = ["router"]
