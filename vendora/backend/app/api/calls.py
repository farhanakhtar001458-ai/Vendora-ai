"""AI phone-agent endpoints — real call lifecycle backed by the LLM client.

`POST /calls/start`      — create a call session and generate the AI script.
`GET  /calls`            — call history.
`GET  /calls/{id}`       — session detail with live transcript.
`POST /calls/{id}/transcript` — append a real transcript segment.
`POST /calls/{id}/complete`  — finalize: AI summary + quotation extraction.
`POST /calls/{id}/cancel`    — cancel the call.
`GET  /calls/provider`      — telephony provider configuration status.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.enums import CallSpeaker, CallStatus
from app.integrations import telephony
from app.models import CallSession, Vendor
from app.schemas.common import ListEnvelope, OkResponse
from app.services import call_service
from app.services.errors import not_found

router = APIRouter(prefix="/calls", tags=["ai-calls"])


class CallStartRequest(BaseModel):
    vendor_id: uuid.UUID
    context: str | None = Field(default=None, max_length=2000)


class TranscriptRequest(BaseModel):
    speaker: CallSpeaker = CallSpeaker.VENDOR
    content: str = Field(min_length=1, max_length=4000)


class CallOut(BaseModel):
    id: str
    vendor_id: str
    vendor_name: str
    vendor_rating: float
    status: CallStatus
    script: str | None
    summary: str | None
    extracted_quote: dict
    negotiation_status: str
    duration_seconds: int
    provider: str
    error: str | None
    started_at: str
    ended_at: str | None
    transcript_count: int


class CallDetailOut(CallOut):
    transcripts: list[dict]


def _call_out(call: CallSession, vendor: Vendor | None, transcript_count: int) -> CallOut:
    return CallOut(
        id=str(call.id),
        vendor_id=str(call.vendor_id),
        vendor_name=vendor.company_name if vendor else "",
        vendor_rating=float(vendor.rating) if vendor else 0.0,
        status=call.status,
        script=call.script,
        summary=call.summary,
        extracted_quote=call.extracted_quote or {},
        negotiation_status=call.negotiation_status,
        duration_seconds=call.duration_seconds,
        provider=call.provider,
        error=call.error,
        started_at=call.started_at.isoformat(),
        ended_at=call.ended_at.isoformat() if call.ended_at else None,
        transcript_count=transcript_count,
    )


async def _load_call(db, org_id: uuid.UUID, call_id: uuid.UUID) -> CallSession:  # noqa: ANN001, ANN201
    call = (
        (await db.execute(select(CallSession).where(CallSession.id == call_id, CallSession.org_id == org_id)))
        .scalars()
        .first()
    )
    if call is None:
        raise not_found("Call session")
    return call


@router.get("", response_model=ListEnvelope[CallOut])
async def list_calls(
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    limit: int = 50,
    offset: int = 0,
    status: CallStatus | None = None,
) -> ListEnvelope[CallOut]:
    from app.schemas.common import page_bounds

    safe_limit, safe_offset = page_bounds(limit, offset)
    stmt = select(CallSession).where(CallSession.org_id == organization.id)
    if status is not None:
        stmt = stmt.where(CallSession.status == status)
    stmt = stmt.order_by(CallSession.started_at.desc()).limit(safe_limit).offset(safe_offset)
    calls = list((await db.execute(stmt)).scalars().all())

    vendors = {
        v.id: v
        for v in (
            await db.execute(select(Vendor).where(Vendor.id.in_([c.vendor_id for c in calls])))
        )
        .scalars()
        .all()
    }
    items = [
        _call_out(c, vendors.get(c.vendor_id), len(c.transcripts))
        for c in calls
    ]
    total = len(items)
    return ListEnvelope[CallOut](items=items, total=total, limit=safe_limit, offset=safe_offset)


@router.get("/provider")
async def provider_status(organization: CurrentOrg, _user: CurrentUser) -> dict:
    provider = telephony.get_provider()
    return {"ok": True, "provider": provider.name, "configured": provider.configured}


@router.post("/start", response_model=CallOut, status_code=201)
async def start_call(
    payload: CallStartRequest,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> CallOut:
    vendor = (
        (
            await db.execute(
                select(Vendor).where(Vendor.id == payload.vendor_id, Vendor.org_id == organization.id)
            )
        )
        .scalars()
        .first()
    )
    if vendor is None:
        raise not_found("Vendor")
    call = await call_service.start_call(
        db, org_id=organization.id, vendor=vendor, actor=actor, context=payload.context
    )
    return _call_out(call, vendor, 0)


@router.get("/{call_id}", response_model=CallDetailOut)
async def get_call(
    call_id: uuid.UUID,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
) -> CallDetailOut:
    call = await _load_call(db, organization.id, call_id)
    vendor = (
        (await db.execute(select(Vendor).where(Vendor.id == call.vendor_id)))
        .scalars()
        .first()
    )
    transcripts = [
        {"speaker": t.speaker.value, "content": t.content, "created_at": t.created_at.isoformat()}
        for t in call.transcripts
    ]
    out = _call_out(call, vendor, len(transcripts))
    return CallDetailOut(**out.model_dump(), transcripts=transcripts)


@router.post("/{call_id}/transcript", response_model=OkResponse)
async def add_transcript(
    call_id: uuid.UUID,
    payload: TranscriptRequest,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
) -> dict:
    call = await _load_call(db, organization.id, call_id)
    if call.status in {CallStatus.COMPLETED, CallStatus.CANCELLED}:
        return {"ok": False, "detail": "This call is already finished."}
    segment = await call_service.append_transcript(
        db, call=call, speaker=payload.speaker, content=payload.content
    )
    return {
        "ok": True,
        "segment": {"speaker": segment.speaker.value, "content": segment.content},
        "status": call.status.value,
    }


@router.post("/{call_id}/complete", response_model=CallOut)
async def complete_call(
    call_id: uuid.UUID,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> CallOut:
    call = await _load_call(db, organization.id, call_id)
    call = await call_service.complete_call(db, call=call)
    vendor = (
        (await db.execute(select(Vendor).where(Vendor.id == call.vendor_id)))
        .scalars()
        .first()
    )
    return _call_out(call, vendor, len(call.transcripts))


@router.post("/{call_id}/cancel", response_model=CallOut)
async def cancel_call(
    call_id: uuid.UUID,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> CallOut:
    call = await _load_call(db, organization.id, call_id)
    call = await call_service.cancel_call(db, call=call, actor=actor)
    vendor = (
        (await db.execute(select(Vendor).where(Vendor.id == call.vendor_id)))
        .scalars()
        .first()
    )
    return _call_out(call, vendor, len(call.transcripts))


__all__ = ["router"]
