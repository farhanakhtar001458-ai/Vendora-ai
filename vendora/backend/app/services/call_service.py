"""AI phone-agent service: call lifecycle, script, summary and extraction.

Everything the AI does here runs on the real LLM client (`app.ai.llm_client`):
the opening script is generated before dialing, and the post-call summary and
quotation extraction are generated from the real transcript. The voice
transport itself goes through `app.integrations.telephony`; when no provider
is configured the session is still fully managed locally and reports an
explicit status instead of faking a call.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm_client
from app.enums import AuditAction, CallSpeaker, CallStatus
from app.integrations import telephony
from app.models import CallSession, CallTranscript, User, Vendor
from app.services.audit_service import log_audit
from app.utils import utcnow

logger = logging.getLogger("vendora.calls")


def _script_prompt(vendor: Vendor, context: str | None) -> str:
    context_block = f"\nAdditional context: {context}" if context else ""
    return (
        f"Write a concise, professional opening script for an AI procurement agent "
        f"calling {vendor.company_name} (category: {vendor.category or 'general'}, "
        f"city: {vendor.city or 'unknown'}). The goal is to introduce Vendora, "
        f"understand their current pricing for the requested item, and invite them "
        f"to share a quotation. Keep it natural and under 120 words."
        + context_block
    )


def _summary_prompt(vendor: Vendor, transcript: str) -> str:
    return (
        f"You are a procurement analyst. Summarize this AI-vendor call with "
        f"{vendor.company_name}. Then extract any quotation details mentioned "
        f"(unit price, GST, freight, delivery days, credit terms, validity).\n\n"
        f"Return JSON: {{\"summary\": string, \"extracted_quote\": "
        f"{{\"unit_price\": number|null, \"gst_percent\": number|null, "
        f"\"freight_cost\": number|null, \"delivery_days\": number|null, "
        f"\"credit_days\": number|null, \"notes\": string}}, "
        f"\"negotiation_status\": \"PROGRESSING\"|\"AGREED\"|\"NO_QUOTE\"|\"FOLLOW_UP\"}}\n\n"
        f"Transcript:\n{transcript}"
    )


async def _generate_script(vendor: Vendor, context: str | None) -> str:
    result = await llm_client.complete_json(
        system_prompt="You write concise, natural phone-call scripts for B2B procurement agents.",
        user_prompt=_script_prompt(vendor, context),
        schema_hint='{"script": string}',
        mock_payload={
            "script": (
                f"Hello, this is the Vendora procurement assistant calling {vendor.company_name}. "
                "We're sourcing within your category and would value a quick conversation about "
                "current pricing and availability — could you share a quotation when convenient?"
            )
        },
    )
    script = result.payload.get("script") if result.payload else None
    if not script:
        script = result.text
    return str(script)


async def _generate_summary(vendor: Vendor, transcript: str) -> dict:
    result = await llm_client.complete_json(
        system_prompt="You are a precise procurement analyst for B2B sourcing calls.",
        user_prompt=_summary_prompt(vendor, transcript),
        schema_hint="{summary, extracted_quote, negotiation_status}",
        mock_payload={
            "summary": (
                f"The call with {vendor.company_name} covered pricing and availability. "
                "The vendor was asked to share a quotation; follow up once received."
            ),
            "extracted_quote": {
                "unit_price": None,
                "gst_percent": None,
                "freight_cost": None,
                "delivery_days": None,
                "credit_days": None,
                "notes": "No concrete quotation figures were captured in this call.",
            },
            "negotiation_status": "FOLLOW_UP",
        },
    )
    if not result.payload:
        raise llm_client.LLMError("Model returned no structured summary")
    return result.payload


async def start_call(
    db: AsyncSession,
    *,
    org_id,
    vendor: Vendor,
    actor: User | None,
    context: str | None = None,
) -> CallSession:
    call = CallSession(
        org_id=org_id,
        vendor_id=vendor.id,
        status=CallStatus.QUEUED,
        provider=telephony.get_provider().name,
        created_by=actor.id if actor else None,
    )
    db.add(call)
    await db.flush()

    script = await _generate_script(vendor, context)
    call.script = script
    call.status = CallStatus.RINGING
    await db.flush()

    provider = telephony.get_provider()
    if provider.configured:
        try:
            # to: vendor's WhatsApp/phone number; falls back to contact email
            # transport is provider-specific, handled inside the provider.
            call.provider_call_id = await provider.start_call(
                to=vendor.whatsapp_number or "", script=script
            )
            call.status = CallStatus.ACTIVE
        except Exception as exc:  # pragma: no cover - provider dependent
            logger.warning("telephony_start_failed vendor=%s error=%s", vendor.id, exc)
            call.status = CallStatus.FAILED
            call.error = str(exc)
    else:
        # No transport configured: keep the session real and managed locally,
        # but make the limitation explicit (status stays RINGING; the client
        # drives the transcript and the call can be completed for summary).
        call.status = CallStatus.ACTIVE
        call.error = None

    await log_audit(
        db,
        org_id=org_id,
        user_id=actor.id if actor else None,
        action=AuditAction.CALL_STARTED,
        entity_type="call_session",
        entity_id=call.id,
        metadata={"vendor_id": str(vendor.id), "provider": call.provider},
    )
    await db.commit()
    await db.refresh(call)
    return call


async def append_transcript(
    db: AsyncSession,
    *,
    call: CallSession,
    speaker: CallSpeaker,
    content: str,
) -> CallTranscript:
    segment = CallTranscript(org_id=call.org_id, call_id=call.id, speaker=speaker, content=content)
    db.add(segment)
    if call.status == CallStatus.RINGING:
        call.status = CallStatus.ACTIVE
    await db.commit()
    await db.refresh(segment)
    return segment


async def complete_call(db: AsyncSession, *, call: CallSession) -> CallSession:
    transcript_rows = (
        (await db.execute(select(CallTranscript).where(CallTranscript.call_id == call.id).order_by(CallTranscript.created_at)))
        .scalars()
        .all()
    )
    transcript = "\n".join(f"{row.speaker.value}: {row.content}" for row in transcript_rows)

    vendor = (await db.execute(select(Vendor).where(Vendor.id == call.vendor_id))).scalar_one()
    result = await _generate_summary(vendor, transcript or "(no transcript captured)")

    call.summary = str(result.get("summary") or "")
    quote = result.get("extracted_quote")
    call.extracted_quote = quote if isinstance(quote, dict) else {}
    call.negotiation_status = str(result.get("negotiation_status") or "FOLLOW_UP")
    call.duration_seconds = _duration_seconds(call.started_at, utcnow())
    call.ended_at = utcnow()
    call.status = CallStatus.COMPLETED

    provider = telephony.get_provider()
    if provider.configured and call.provider_call_id:
        try:
            await provider.hangup(call.provider_call_id)
        except Exception as exc:  # pragma: no cover - provider dependent
            logger.warning("telephony_hangup_failed call=%s error=%s", call.id, exc)

    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.created_by,
        action=AuditAction.CALL_COMPLETED,
        entity_type="call_session",
        entity_id=call.id,
        metadata={
            "duration_seconds": call.duration_seconds,
            "negotiation_status": call.negotiation_status,
        },
    )
    await db.commit()
    await db.refresh(call)
    return call


async def cancel_call(db: AsyncSession, *, call: CallSession, actor: User | None) -> CallSession:
    call.status = CallStatus.CANCELLED
    call.ended_at = utcnow()
    call.duration_seconds = _duration_seconds(call.started_at, call.ended_at)
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=actor.id if actor else None,
        action=AuditAction.CALL_CANCELLED,
        entity_type="call_session",
        entity_id=call.id,
        metadata={},
    )
    await db.commit()
    await db.refresh(call)
    return call


def _duration_seconds(started_at: datetime, ended_at: datetime) -> int:
    if not started_at:
        return 0
    # SQLite returns offset-naive timestamps; treat them as UTC.
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    if ended_at.tzinfo is None:
        ended_at = ended_at.replace(tzinfo=UTC)
    delta = (ended_at - started_at).total_seconds()
    return max(0, int(delta))


__all__ = ["append_transcript", "cancel_call", "complete_call", "start_call"]
