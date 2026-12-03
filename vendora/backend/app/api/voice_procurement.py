"""AI voice procurement REST API (`/api/v1/voice-procurement/...`).

Conventions follow the rest of the API: Bearer/cookie auth, tenant scoping through
`CurrentOrg`, role gates (ADMIN/BUYER act, APPROVER reads), the shared error envelope,
`{items,total,limit,offset}` lists, audit logging, and `Idempotency-Key` on creation.
Phone numbers are never returned in clear text — only masked.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Header, Query, Request, status

from app.auth.dependencies import AdminUser, CurrentOrg, CurrentUser, DbSession
from app.enums import UserRole, VoiceCallStatus, VoiceCampaignStatus
from app.models import User
from app.schemas.common import ListEnvelope, OkResponse, page_bounds
from app.schemas.voice import (
    BuyerDecisionIn,
    CampaignCancel,
    CampaignCreate,
    CampaignStart,
    ConferenceAiIn,
    ConferenceSpeakIn,
    NegotiationCreate,
    PhoneRequest,
    PhoneVerify,
    QuotationVerify,
    SimulateCall,
)
from app.services import voice_service as voice
from app.services.errors import conflict, forbidden, unprocessable
from app.voice.comparison import ComparisonError

router = APIRouter(prefix="/voice-procurement", tags=["voice-procurement"])


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _require_buyer(actor: User) -> None:
    if actor.role not in {UserRole.ADMIN, UserRole.BUYER}:
        raise forbidden("Voice procurement actions require the ADMIN or BUYER role", code="VOICE_ROLE_REQUIRED")


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def _ensure_enabled() -> None:
    if not voice.settings.voice_is_enabled:
        raise conflict("Voice procurement is disabled on this deployment", code="VOICE_DISABLED")


def _call_status(value: str | None) -> VoiceCallStatus | None:
    if not value:
        return None
    try:
        return VoiceCallStatus(value.upper())
    except ValueError as exc:
        raise unprocessable(f"Unknown call status: {value}", code="UNKNOWN_STATUS") from exc


def _campaign_status(value: str | None) -> VoiceCampaignStatus | None:
    if not value:
        return None
    try:
        return VoiceCampaignStatus(value.upper())
    except ValueError as exc:
        raise unprocessable(f"Unknown campaign status: {value}", code="UNKNOWN_STATUS") from exc


# --------------------------------------------------------------------------- #
# Configuration and dashboard
# --------------------------------------------------------------------------- #


@router.get("/config")
async def get_config(organization: CurrentOrg, actor: CurrentUser) -> dict[str, Any]:
    """Provider readiness, capabilities and limits. Contains no secrets."""
    return voice.voice_config()


@router.get("/dashboard")
async def get_dashboard(organization: CurrentOrg, actor: CurrentUser, db: DbSession) -> dict[str, Any]:
    """KPI cards, real call-status counts and recent calls for the AI Voice Procurement page."""
    return await voice.dashboard(db, org_id=organization.id)


# --------------------------------------------------------------------------- #
# Vendor discovery and campaigns
# --------------------------------------------------------------------------- #


@router.get("/rfqs/{rfq_id}/vendors")
async def discover_rfq_vendors(
    rfq_id: uuid.UUID,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
    category: str | None = Query(default=None, max_length=80),
    city: str | None = Query(default=None, max_length=80),
) -> dict[str, Any]:
    """Vendors that can be called for an RFQ, with scores, reasons and exclusions."""
    rows = await voice.preview_vendors(db, org_id=organization.id, rfq_id=rfq_id, category=category, city=city)
    return {
        "items": rows,
        "total": len(rows),
        "eligible": sum(1 for row in rows if row["eligible"]),
    }


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
async def create_campaign(
    payload: CampaignCreate,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=120),
) -> dict[str, Any]:
    """Create a campaign for an RFQ. Re-sending the same `Idempotency-Key` returns the same campaign."""
    _require_buyer(actor)
    _ensure_enabled()
    campaign = await voice.create_campaign(
        db,
        org=organization,
        user=actor,
        rfq_id=payload.rfq_id,
        vendor_ids=payload.vendor_ids,
        buyer_phone=payload.buyer_phone,
        language=payload.language,
        max_vendors=payload.max_vendors,
        target_unit_price=payload.target_unit_price,
        requirements=payload.requirements,
        idempotency_key=idempotency_key,
        ip_address=_client_ip(request),
    )
    await db.commit()
    return voice.campaign_out(campaign)


@router.get("/campaigns", response_model=ListEnvelope[dict])
async def list_campaigns(
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int | None = Query(default=None),
    offset: int | None = Query(default=None),
) -> ListEnvelope[dict]:
    safe_limit, safe_offset = page_bounds(limit, offset)
    rows, total = await voice.list_campaigns(
        db, org_id=organization.id, limit=safe_limit, offset=safe_offset, status=_campaign_status(status_filter)
    )
    return ListEnvelope[dict](
        items=[voice.campaign_out(row) for row in rows], total=total, limit=safe_limit, offset=safe_offset
    )


@router.get("/campaigns/{campaign_id}")
async def get_campaign(
    campaign_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    return await voice.campaign_detail(db, org_id=organization.id, campaign_id=campaign_id)


@router.get("/campaigns/{campaign_id}/vendors")
async def get_campaign_vendors(
    campaign_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """The discovery snapshot shown before any call was placed."""
    campaign = await voice.load_campaign(db, org_id=organization.id, campaign_id=campaign_id)
    rows = list(campaign.vendor_selection_json or [])
    return {"items": rows, "total": len(rows)}


@router.post("/campaigns/{campaign_id}/start")
async def start_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignStart,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    """Start (or resume) dialling. `confirm` must be true — this is the authorisation to call."""
    _require_buyer(actor)
    campaign = await voice.load_campaign(db, org_id=organization.id, campaign_id=campaign_id)
    if campaign.status == VoiceCampaignStatus.RUNNING:
        return voice.campaign_out(campaign)  # idempotent
    campaign = await voice.start_campaign(
        db, org=organization, user=actor, campaign=campaign, confirm=payload.confirm, ip_address=_client_ip(request)
    )
    await db.commit()
    return voice.campaign_out(campaign)


@router.post("/campaigns/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: uuid.UUID, request: Request, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    _require_buyer(actor)
    campaign = await voice.load_campaign(db, org_id=organization.id, campaign_id=campaign_id)
    campaign = await voice.pause_campaign(db, org=organization, user=actor, campaign=campaign, ip_address=_client_ip(request))
    await db.commit()
    return voice.campaign_out(campaign)


@router.post("/campaigns/{campaign_id}/resume")
async def resume_campaign(
    campaign_id: uuid.UUID, request: Request, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Resume a paused campaign (same explicit authorisation as start)."""
    _require_buyer(actor)
    campaign = await voice.load_campaign(db, org_id=organization.id, campaign_id=campaign_id)
    if campaign.status == VoiceCampaignStatus.RUNNING:
        return voice.campaign_out(campaign)
    campaign = await voice.start_campaign(
        db, org=organization, user=actor, campaign=campaign, confirm=True, ip_address=_client_ip(request)
    )
    await db.commit()
    return voice.campaign_out(campaign)


@router.post("/campaigns/{campaign_id}/cancel")
async def cancel_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignCancel,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    _require_buyer(actor)
    campaign = await voice.load_campaign(db, org_id=organization.id, campaign_id=campaign_id)
    campaign = await voice.cancel_campaign(
        db, org=organization, user=actor, campaign=campaign, reason=payload.reason, ip_address=_client_ip(request)
    )
    await db.commit()
    return voice.campaign_out(campaign)


# --------------------------------------------------------------------------- #
# Calls
# --------------------------------------------------------------------------- #


@router.get("/calls", response_model=ListEnvelope[dict])
async def list_calls(
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
    campaign_id: uuid.UUID | None = Query(default=None),
    rfq_id: uuid.UUID | None = Query(default=None),
    limit: int | None = Query(default=None),
    offset: int | None = Query(default=None),
) -> ListEnvelope[dict]:
    safe_limit, safe_offset = page_bounds(limit, offset)
    rows, total = await voice.list_calls(
        db,
        org_id=organization.id,
        limit=safe_limit,
        offset=safe_offset,
        status=_call_status(status_filter),
        campaign_id=campaign_id,
        rfq_id=rfq_id,
    )
    items = [await voice.call_out(db, row) for row in rows]
    return ListEnvelope[dict](items=items, total=total, limit=safe_limit, offset=safe_offset)


@router.get("/calls/{call_id}")
async def get_call(call_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession) -> dict[str, Any]:
    call = await voice.load_call(db, org_id=organization.id, call_id=call_id)
    return await voice.call_out(db, call)


@router.get("/calls/{call_id}/transcript")
async def get_call_transcript(
    call_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Transcript of a call. Every access is written to the audit log."""
    items = await voice.get_transcript(db, org_id=organization.id, call_id=call_id, user_id=actor.id)
    await db.commit()
    return {"items": items, "total": len(items)}


@router.get("/calls/{call_id}/quotation")
async def get_call_quotation(
    call_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    return await voice.get_call_quotation(db, org_id=organization.id, call_id=call_id)


@router.post("/calls/{call_id}/pause")
async def pause_call(
    call_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Hold the vendor now and defer the buyer call."""
    _require_buyer(actor)
    call = await voice.load_call(db, org_id=organization.id, call_id=call_id)
    call = await voice.pause_call(db, org=organization, user=actor, call=call)
    await db.commit()
    return await voice.call_out(db, call)


@router.post("/calls/{call_id}/resume")
async def resume_call(
    call_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Dial the buyer now while the vendor is still on hold."""
    _require_buyer(actor)
    call = await voice.load_call(db, org_id=organization.id, call_id=call_id)
    call = await voice.resume_call(db, org=organization, user=actor, call=call)
    await db.commit()
    return await voice.call_out(db, call)


@router.post("/calls/{call_id}/buyer-approval")
async def buyer_approval(
    call_id: uuid.UUID,
    payload: BuyerDecisionIn,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    """Buyer decision from the dashboard: APPROVED dials the buyer; DECLINED/CALL_LATER release the vendor."""
    _require_buyer(actor)
    call = await voice.load_call(db, org_id=organization.id, call_id=call_id)
    call = await voice.buyer_decision(
        db,
        org=organization,
        user=actor,
        call=call,
        decision=payload.decision,
        notes=payload.notes,
        ip_address=_client_ip(request),
    )
    await db.commit()
    return await voice.call_out(db, call)


@router.post("/calls/{call_id}/negotiations", status_code=status.HTTP_201_CREATED)
async def record_negotiation(
    call_id: uuid.UUID,
    payload: NegotiationCreate,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    """Record a price or term agreed during the three-way conference."""
    _require_buyer(actor)
    call = await voice.load_call(db, org_id=organization.id, call_id=call_id)
    result = await voice.record_manual_negotiation(
        db,
        org=organization,
        user=actor,
        call=call,
        payload=payload.model_dump(),
        ip_address=_client_ip(request),
    )
    await db.commit()
    return result


@router.post("/calls/{call_id}/retry")
async def retry_call(
    call_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Retry a failed or callback-required call (bounded by the attempt limit)."""
    _require_buyer(actor)
    call = await voice.load_call(db, org_id=organization.id, call_id=call_id)
    call = await voice.retry_call(db, org=organization, user=actor, call=call)
    await db.commit()
    return await voice.call_out(db, call)


@router.post("/calls/{call_id}/simulate")
async def simulate_call(
    call_id: uuid.UUID, payload: SimulateCall, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Run a scripted call with the mock provider (never available with a real provider)."""
    _require_buyer(actor)
    call = await voice.load_call(db, org_id=organization.id, call_id=call_id)
    call = await voice.simulate_call(
        db, call, vendor_script=payload.vendor_script, buyer_reply=payload.buyer_reply
    )
    await db.commit()
    return await voice.call_out(db, call)


# --------------------------------------------------------------------------- #
# Conferences
# --------------------------------------------------------------------------- #


@router.get("/conferences/{conference_id}")
async def get_conference(
    conference_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    conference = await voice.load_conference(db, org_id=organization.id, conference_id=conference_id)
    call = await voice.load_call(db, org_id=organization.id, call_id=conference.call_id)
    return (await voice.call_out(db, call))["conference"] or {}


@router.post("/conferences/{conference_id}/end")
async def end_conference(
    conference_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    _require_buyer(actor)
    conference = await voice.load_conference(db, org_id=organization.id, conference_id=conference_id)
    conference = await voice.end_conference(db, org=organization, user=actor, conference=conference)
    await db.commit()
    return {"ok": True, "status": conference.status.value, "end_reason": conference.end_reason}


@router.post("/conferences/{conference_id}/ai")
async def set_conference_ai(
    conference_id: uuid.UUID, payload: ConferenceAiIn, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Enable/disable or mute/unmute the AI on the bridge."""
    _require_buyer(actor)
    conference = await voice.load_conference(db, org_id=organization.id, conference_id=conference_id)
    conference = await voice.set_ai_state(db, conference=conference, enabled=payload.enabled, muted=payload.muted)
    await db.commit()
    return {"ai_enabled": conference.ai_enabled, "ai_muted": conference.ai_muted}


@router.post("/conferences/{conference_id}/speak")
async def speak_in_conference(
    conference_id: uuid.UUID, payload: ConferenceSpeakIn, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Have the AI say something on the bridge."""
    _require_buyer(actor)
    conference = await voice.load_conference(db, org_id=organization.id, conference_id=conference_id)
    result = await voice.speak_in_conference(db, conference=conference, text=payload.text)
    await db.commit()
    return result


# --------------------------------------------------------------------------- #
# Quotations, comparison, summary
# --------------------------------------------------------------------------- #


@router.get("/rfqs/{rfq_id}/quotations")
async def list_rfq_quotations(
    rfq_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    items = await voice.list_quotations(db, org_id=organization.id, rfq_id=rfq_id)
    return {"items": items, "total": len(items)}


@router.get("/rfqs/{rfq_id}/comparison")
async def compare_rfq_quotations(
    rfq_id: uuid.UUID,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
    unit_price: float | None = Query(default=None, ge=0, le=1),
    known_total: float | None = Query(default=None, ge=0, le=1),
    delivery_days: float | None = Query(default=None, ge=0, le=1),
    warranty_months: float | None = Query(default=None, ge=0, le=1),
) -> dict[str, Any]:
    """Transparent comparison with configurable weights (omit for the defaults).

    The engine never auto-selects a vendor; `recommended_vendor_id` is always null.
    """
    weights = {
        name: value
        for name, value in (
            ("unit_price", unit_price),
            ("known_total", known_total),
            ("delivery_days", delivery_days),
            ("warranty_months", warranty_months),
        )
        if value is not None
    }
    try:
        return await voice.rfq_comparison(db, org_id=organization.id, rfq_id=rfq_id, weights=weights or None)
    except ComparisonError as exc:
        raise unprocessable(str(exc), code="INVALID_WEIGHTS") from exc


@router.get("/rfqs/{rfq_id}/summary")
async def get_rfq_summary(
    rfq_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Structured procurement summary for every voice call on an RFQ."""
    return await voice.rfq_summary(db, org_id=organization.id, rfq_id=rfq_id)


@router.post("/quotations/{quotation_id}/verify")
async def verify_quotation(
    quotation_id: uuid.UUID,
    payload: QuotationVerify,
    request: Request,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    """Move fields from 'vendor claim' to 'verified' with evidence."""
    _require_buyer(actor)
    result = await voice.verify_quotation_fields(
        db,
        org=organization,
        user=actor,
        quotation_id=quotation_id,
        fields=payload.fields,
        ip_address=_client_ip(request),
    )
    await db.commit()
    return result


# --------------------------------------------------------------------------- #
# Buyer phone verification and retention
# --------------------------------------------------------------------------- #


@router.post("/buyer-phone/request-verification")
async def request_phone_verification(
    payload: PhoneRequest, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    _require_buyer(actor)
    result = await voice.request_phone_verification(db, org=organization, user=actor, phone=payload.phone)
    await db.commit()
    return result


@router.post("/buyer-phone/verify")
async def verify_phone(
    payload: PhoneVerify, organization: CurrentOrg, actor: CurrentUser, db: DbSession
) -> dict[str, Any]:
    _require_buyer(actor)
    result = await voice.verify_phone(db, org=organization, user=actor, code=payload.code)
    await db.commit()
    return result


@router.post("/admin/purge", response_model=OkResponse)
async def purge_expired(organization: CurrentOrg, actor: AdminUser, db: DbSession) -> dict[str, Any]:
    """Apply the retention window: delete expired transcripts, recordings and codes."""
    result = await voice.purge_expired(db, org_id=organization.id)
    await db.commit()
    return {"ok": True, **result}
