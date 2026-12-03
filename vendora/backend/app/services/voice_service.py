"""AI voice procurement service — campaigns, calls, conferences and quotations.

This module owns the whole voice workflow and is the only place that talks to a
telephony provider. Routers, the media-stream handler and the job worker call into it.

The mandated call sequence is enforced here:

    vendor leg → vendor accepts → vendor held on the conference bridge (never hung up)
    → buyer leg → AI explains the quotation → explicit buyer approval
    → buyer joins the SAME bridge → three-way conversation (AI + buyer + vendor)

Every status change goes through :func:`_transition`, which rejects illegal moves, so a
provider event can never report a state the call did not reach (for example
``CONFERENCE_ACTIVE`` when the bridge could not be created).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.crypto import generate_code, hash_code, mask_phone, normalise_e164, sign, verify, verify_code
from app.enums import (
    AuditAction,
    DispatchChannel,
    QuoteStatus,
    RfqStatus,
    VoiceBuyerDecision,
    VoiceCallStatus,
    VoiceCampaignStatus,
    VoiceConferenceStatus,
    VoiceConsentStatus,
    VoiceConsentType,
    VoiceJobStatus,
    VoiceJobType,
    VoiceNegotiationEventType,
    VoiceParticipantStatus,
    VoiceParticipantType,
    VoiceQuotationStatus,
)
from app.models import (
    Organization,
    Quote,
    Rfq,
    User,
    Vendor,
    VendorQuotation,
    VoiceCall,
    VoiceCampaign,
    VoiceConference,
    VoiceConsent,
    VoiceJob,
    VoiceNegotiationEvent,
    VoiceParticipant,
    VoicePhoneVerification,
    VoiceTranscript,
)
from app.services import voice_jobs
from app.services.audit_service import log_audit
from app.services.costing import compute_landed_cost
from app.services.errors import (
    VendoraHTTPError,
    bad_request,
    conflict,
    not_found,
    service_unavailable,
    unprocessable,
)
from app.services.orchestration_service import load_rfq_for_org
from app.voice.comparison import compare
from app.voice.conversation import AgentTurn, CallContext, ConversationManager, VendorStage
from app.voice.discovery import discover_vendors
from app.voice.extraction import (
    QUOTATION_FIELDS,
    REPORTED_FIELDS,
    ExtractionResult,
    detect_language,
    extract_fields_ai,
    known_total,
    not_provided,
)
from app.voice.telephony import (
    ConferenceJoinOptions,
    ProviderEvent,
    TelephonyError,
    TelephonyProvider,
    get_telephony_provider,
)

logger = logging.getLogger("vendora.voice.service")
manager = ConversationManager()

API = settings.api_v1_prefix

ACTIVE_STATUSES: frozenset[VoiceCallStatus] = frozenset(
    {
        VoiceCallStatus.INITIATING,
        VoiceCallStatus.RINGING_VENDOR,
        VoiceCallStatus.VENDOR_CONNECTED,
        VoiceCallStatus.AI_NEGOTIATING,
        VoiceCallStatus.WAITING_FOR_BUYER,
        VoiceCallStatus.CALLING_BUYER,
        VoiceCallStatus.BUYER_CONNECTED,
        VoiceCallStatus.CONFERENCE_ACTIVE,
    }
)
TERMINAL_STATUSES: frozenset[VoiceCallStatus] = frozenset(
    {
        VoiceCallStatus.COMPLETED,
        VoiceCallStatus.FAILED,
        VoiceCallStatus.CANCELLED,
        VoiceCallStatus.CALLBACK_REQUIRED,
    }
)

ALLOWED_TRANSITIONS: dict[VoiceCallStatus, frozenset[VoiceCallStatus]] = {
    VoiceCallStatus.PENDING: frozenset({VoiceCallStatus.INITIATING, VoiceCallStatus.CANCELLED, VoiceCallStatus.FAILED}),
    VoiceCallStatus.INITIATING: frozenset(
        {VoiceCallStatus.RINGING_VENDOR, VoiceCallStatus.VENDOR_CONNECTED, VoiceCallStatus.FAILED, VoiceCallStatus.CANCELLED}
    ),
    VoiceCallStatus.RINGING_VENDOR: frozenset(
        {VoiceCallStatus.VENDOR_CONNECTED, VoiceCallStatus.FAILED, VoiceCallStatus.CANCELLED}
    ),
    VoiceCallStatus.VENDOR_CONNECTED: frozenset(
        {
            VoiceCallStatus.AI_NEGOTIATING,
            VoiceCallStatus.WAITING_FOR_BUYER,
            VoiceCallStatus.FAILED,
            VoiceCallStatus.CANCELLED,
            VoiceCallStatus.CALLBACK_REQUIRED,
        }
    ),
    VoiceCallStatus.AI_NEGOTIATING: frozenset(
        {
            VoiceCallStatus.WAITING_FOR_BUYER,
            VoiceCallStatus.FAILED,
            VoiceCallStatus.CANCELLED,
            VoiceCallStatus.CALLBACK_REQUIRED,
        }
    ),
    VoiceCallStatus.WAITING_FOR_BUYER: frozenset(
        {
            VoiceCallStatus.CALLING_BUYER,
            VoiceCallStatus.BUYER_CONNECTED,
            VoiceCallStatus.COMPLETED,
            VoiceCallStatus.FAILED,
            VoiceCallStatus.CANCELLED,
            VoiceCallStatus.CALLBACK_REQUIRED,
        }
    ),
    VoiceCallStatus.CALLING_BUYER: frozenset(
        {
            VoiceCallStatus.BUYER_CONNECTED,
            VoiceCallStatus.COMPLETED,
            VoiceCallStatus.FAILED,
            VoiceCallStatus.CANCELLED,
            VoiceCallStatus.CALLBACK_REQUIRED,
        }
    ),
    VoiceCallStatus.BUYER_CONNECTED: frozenset(
        {
            VoiceCallStatus.CONFERENCE_ACTIVE,
            VoiceCallStatus.COMPLETED,
            VoiceCallStatus.FAILED,
            VoiceCallStatus.CANCELLED,
            VoiceCallStatus.CALLBACK_REQUIRED,
        }
    ),
    VoiceCallStatus.CONFERENCE_ACTIVE: frozenset(
        {VoiceCallStatus.COMPLETED, VoiceCallStatus.FAILED, VoiceCallStatus.CANCELLED}
    ),
    VoiceCallStatus.COMPLETED: frozenset(),
    VoiceCallStatus.FAILED: frozenset({VoiceCallStatus.INITIATING, VoiceCallStatus.CANCELLED}),
    VoiceCallStatus.CANCELLED: frozenset(),
    VoiceCallStatus.CALLBACK_REQUIRED: frozenset({VoiceCallStatus.INITIATING, VoiceCallStatus.CANCELLED}),
}

RETRYABLE_FAILURES = {"busy", "no-answer", "no_answer", "failed", "timeout", "provider_network_error", "provider_http_500", "provider_http_502", "provider_http_503", "provider_http_504", "provider_http_429"}


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def utcnow() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _ev(value: Any) -> str:
    """Enum member or plain string → its string value.

    Rows constructed in Python (before a refresh) can hold the raw string, so every
    serialiser goes through this instead of assuming `.value`.
    """
    return value.value if isinstance(value, Enum) else str(value)


def _dec(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


#: Quotation fields the API always renders with two decimals (₹ amounts and percentages).
MONEY_FIELDS = frozenset({"unit_price", "gst_percent", "freight_cost", "other_charges", "total_price"})


def _money_str(value: Any) -> str | None:
    """Serialise money with a fixed scale so clients never see `1150` vs `1150.00`."""
    if value is None:
        return None
    try:
        return format(Decimal(str(value)).quantize(Decimal("0.01")), "f")
    except (ArithmeticError, ValueError):
        return str(value)


def _field_out(name: str, value: Any) -> Any:
    return _money_str(value) if name in MONEY_FIELDS else (_dec(value) if isinstance(value, Decimal) else value)


def _rate_limited(detail: str) -> VendoraHTTPError:
    return VendoraHTTPError(429, detail, code="RATE_LIMITED")


def calling_window_open(now: datetime | None = None) -> bool:
    """True when the local hour is inside the configured calling window."""
    start, end = settings.voice_calling_window_start, settings.voice_calling_window_end
    if start == end or (start <= 0 and end >= 24):
        return True
    try:
        local = (now or utcnow()).astimezone(ZoneInfo(settings.voice_timezone))
    except Exception:  # noqa: BLE001 - unknown tz falls back to UTC
        local = now or utcnow()
    if start < end:
        return start <= local.hour < end
    return local.hour >= start or local.hour < end  # window crosses midnight


def provider() -> TelephonyProvider:
    return get_telephony_provider()


def voice_config() -> dict[str, Any]:
    """Non-secret readiness and limits for the dashboard."""
    telephony = provider()
    return {
        "enabled": settings.voice_is_enabled,
        "provider": telephony.name,
        "is_mock": telephony.name == "mock",
        "ready": telephony.is_ready(),
        "missing_credentials": telephony.missing_credentials(),
        "speech_mode": settings.voice_speech_mode,
        "language": settings.voice_agent_language,
        "agent_name": settings.voice_agent_name,
        "recording_enabled": settings.voice_recording_enabled,
        "recording_consent_required": settings.voice_recording_consent_required,
        "live_transcription_enabled": settings.voice_live_transcription_enabled,
        "capabilities": {
            "speech_turns": telephony.supports_speech_turns,
            "media_stream": telephony.supports_media_stream,
            "hold": telephony.supports_hold,
            "conference": telephony.supports_conference,
            "recording": telephony.supports_recording,
            "vendor_hold_during_buyer_call": telephony.supports_vendor_hold_during_buyer_call,
        },
        "limits": {
            "max_concurrent_calls": settings.voice_max_concurrent_calls,
            "max_call_attempts": settings.voice_max_call_attempts,
            "daily_call_limit": settings.voice_daily_call_limit,
            "campaign_start_limit_per_hour": settings.voice_campaign_start_limit_per_hour,
            "hold_timeout_seconds": settings.voice_hold_timeout,
            "call_timeout_seconds": settings.voice_call_timeout,
            "retry_delay_seconds": settings.voice_retry_delay_seconds,
        },
        "calling_window": {
            "timezone": settings.voice_timezone,
            "start_hour": settings.voice_calling_window_start,
            "end_hour": settings.voice_calling_window_end,
            "open": calling_window_open(),
        },
        "data_retention_days": settings.voice_data_retention_days,
        "statuses": [status.value for status in VoiceCallStatus],
    }


# --------------------------------------------------------------------------- #
# Signed provider URLs
# --------------------------------------------------------------------------- #


def _token(call_id: uuid.UUID, purpose: str) -> str:
    return sign(f"{call_id}:{purpose}")


def verify_leg_token(call_id: uuid.UUID, role: str, token: str | None) -> bool:
    return verify(f"{call_id}:{role}", token)


def verify_webhook_token(call_id: uuid.UUID, token: str | None) -> bool:
    return verify(f"{call_id}:webhook", token)


def leg_url(call_id: uuid.UUID, role: str) -> str:
    """TwiML / ExoML instructions for a leg."""
    return settings.voice_public_url(
        f"{API}/telephony/{provider().name}/voice?call_id={call_id}&role={role}&token={_token(call_id, role)}"
    )


def gather_url(call_id: uuid.UUID, role: str) -> str:
    return settings.voice_public_url(
        f"{API}/telephony/{provider().name}/gather?call_id={call_id}&role={role}&token={_token(call_id, role)}"
    )


def webhook_url(call_id: uuid.UUID) -> str:
    return settings.voice_public_url(
        f"{API}/webhooks/{provider().name}?call_id={call_id}&token={_token(call_id, 'webhook')}"
    )


def stream_url(call_id: uuid.UUID, role: str) -> str:
    base = settings.app_base_url.rstrip("/")
    base = base.replace("https://", "wss://", 1) if base.startswith("https://") else base.replace("http://", "ws://", 1)
    return f"{base}{API}/media-stream/{provider().name}?call_id={call_id}&role={role}&token={_token(call_id, role)}"


def hold_music_url() -> str | None:
    """Music-on-hold URL for the provider (our own looping TwiML when unset)."""
    configured = provider().hold_music_url()
    if configured:
        return configured
    if provider().name == "twilio":
        return settings.voice_public_url(f"{API}/telephony/twilio/hold-music?token={sign('hold-music')}")
    return None


# --------------------------------------------------------------------------- #
# Loaders
# --------------------------------------------------------------------------- #


async def load_campaign(db: AsyncSession, *, org_id: uuid.UUID, campaign_id: uuid.UUID) -> VoiceCampaign:
    campaign = (
        await db.execute(select(VoiceCampaign).where(VoiceCampaign.id == campaign_id, VoiceCampaign.org_id == org_id))
    ).scalar_one_or_none()
    if campaign is None:
        raise not_found("Voice campaign", code="VOICE_CAMPAIGN_NOT_FOUND")
    return campaign


async def load_call(db: AsyncSession, *, org_id: uuid.UUID, call_id: uuid.UUID) -> VoiceCall:
    call = (
        await db.execute(select(VoiceCall).where(VoiceCall.id == call_id, VoiceCall.org_id == org_id))
    ).scalar_one_or_none()
    if call is None:
        raise not_found("Voice call", code="VOICE_CALL_NOT_FOUND")
    return call


async def load_conference(db: AsyncSession, *, org_id: uuid.UUID, conference_id: uuid.UUID) -> VoiceConference:
    conference = (
        await db.execute(
            select(VoiceConference).where(VoiceConference.id == conference_id, VoiceConference.org_id == org_id)
        )
    ).scalar_one_or_none()
    if conference is None:
        raise not_found("Voice conference", code="VOICE_CONFERENCE_NOT_FOUND")
    return conference


async def _conference_for_call(db: AsyncSession, call_id: uuid.UUID) -> VoiceConference | None:
    return (
        await db.execute(select(VoiceConference).where(VoiceConference.call_id == call_id))
    ).scalar_one_or_none()


async def _latest_quotation(db: AsyncSession, call_id: uuid.UUID) -> VendorQuotation | None:
    return (
        await db.execute(
            select(VendorQuotation)
            .where(VendorQuotation.call_id == call_id, VendorQuotation.is_latest.is_(True))
            .order_by(VendorQuotation.version.desc())
        )
    ).scalars().first()


async def get_call_quotation(db: AsyncSession, *, org_id: uuid.UUID, call_id: uuid.UUID) -> dict[str, Any]:
    """Latest structured quotation for a call (or an explicit "not provided" list)."""
    call = await load_call(db, org_id=org_id, call_id=call_id)
    quotation = await _latest_quotation(db, call.id)
    if quotation is None:
        return {"quotation": None, "not_provided": list(REPORTED_FIELDS)}
    return {"quotation": quotation_out(quotation)}


async def _bundle(db: AsyncSession, call: VoiceCall) -> dict[str, Any]:
    campaign = (
        await db.execute(select(VoiceCampaign).where(VoiceCampaign.id == call.campaign_id))
    ).scalar_one()
    rfq = (await db.execute(select(Rfq).where(Rfq.id == call.rfq_id))).scalar_one()
    vendor = (await db.execute(select(Vendor).where(Vendor.id == call.vendor_id))).scalar_one()
    org = (await db.execute(select(Organization).where(Organization.id == call.org_id))).scalar_one()
    buyer = None
    if call.buyer_user_id:
        buyer = (await db.execute(select(User).where(User.id == call.buyer_user_id))).scalar_one_or_none()
    quotation = await _latest_quotation(db, call.id)
    return {
        "campaign": campaign,
        "rfq": rfq,
        "vendor": vendor,
        "org": org,
        "buyer": buyer,
        "quotation": quotation,
    }


# --------------------------------------------------------------------------- #
# State machine
# --------------------------------------------------------------------------- #


def _transition(call: VoiceCall, new_status: VoiceCallStatus, *, reason: str | None = None) -> bool:
    """Move a call to `new_status` if the transition is legal. Returns True when applied."""
    if call.status == new_status:
        return True
    allowed = ALLOWED_TRANSITIONS.get(call.status, frozenset())
    if new_status not in allowed:
        logger.warning(
            "voice_illegal_transition call_id=%s from=%s to=%s reason=%s",
            call.id,
            call.status.value,
            new_status.value,
            reason,
        )
        return False
    logger.info("voice_status call_id=%s from=%s to=%s reason=%s", call.id, call.status.value, new_status.value, reason)
    call.status = new_status
    now = utcnow()
    if new_status == VoiceCallStatus.VENDOR_CONNECTED and call.vendor_connected_at is None:
        call.vendor_connected_at = now
    elif new_status == VoiceCallStatus.WAITING_FOR_BUYER:
        call.hold_started_at = now
        call.hold_deadline_at = now + timedelta(seconds=settings.voice_hold_timeout)
    elif new_status == VoiceCallStatus.CALLING_BUYER:
        call.buyer_called_at = now
    elif new_status == VoiceCallStatus.BUYER_CONNECTED:
        call.buyer_connected_at = now
    elif new_status == VoiceCallStatus.CONFERENCE_ACTIVE:
        call.conference_started_at = now
    elif new_status in TERMINAL_STATUSES:
        call.ended_at = now
        if call.vendor_connected_at:
            started = _aware(call.vendor_connected_at)
            call.duration_seconds = max(0, int((now - started).total_seconds())) if started else None
    if reason and new_status in {VoiceCallStatus.FAILED, VoiceCallStatus.CANCELLED, VoiceCallStatus.CALLBACK_REQUIRED}:
        call.failure_reason = (call.failure_reason or "") + (f"; {reason}" if call.failure_reason else reason)
    return True


# --------------------------------------------------------------------------- #
# Transcripts, consents, participants
# --------------------------------------------------------------------------- #


async def add_transcript(
    db: AsyncSession,
    call: VoiceCall,
    *,
    speaker: VoiceParticipantType,
    text: str,
    language: str | None = None,
    confidence: float | None = None,
    source: str = "PROVIDER_STT",
) -> VoiceTranscript:
    sequence = (
        await db.execute(select(func.coalesce(func.max(VoiceTranscript.sequence), 0)).where(VoiceTranscript.call_id == call.id))
    ).scalar_one()
    row = VoiceTranscript(
        org_id=call.org_id,
        call_id=call.id,
        speaker=speaker,
        text=text.strip()[:8000],
        language=language or settings.voice_agent_language,
        confidence=Decimal(str(round(confidence, 3))) if confidence is not None else None,
        sequence=int(sequence) + 1,
        source=source,
    )
    db.add(row)
    await db.flush()
    return row


async def record_consent(
    db: AsyncSession,
    call: VoiceCall,
    *,
    consent_type: VoiceConsentType,
    status: VoiceConsentStatus,
    evidence_text: str | None = None,
    evidence_source: str = "VOICE",
    vendor_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> VoiceConsent:
    consent = VoiceConsent(
        org_id=call.org_id,
        call_id=call.id,
        campaign_id=call.campaign_id,
        vendor_id=vendor_id,
        user_id=user_id,
        consent_type=consent_type,
        status=status,
        evidence_text=(evidence_text or "")[:4000] or None,
        evidence_source=evidence_source,
        ip_address=ip_address,
        granted_at=utcnow() if status == VoiceConsentStatus.GRANTED else None,
    )
    db.add(consent)
    await db.flush()
    return consent


async def _has_consent(db: AsyncSession, call_id: uuid.UUID, consent_type: VoiceConsentType) -> bool:
    count = (
        await db.execute(
            select(func.count())
            .select_from(VoiceConsent)
            .where(VoiceConsent.call_id == call_id, VoiceConsent.consent_type == consent_type)
        )
    ).scalar_one()
    return bool(count)


async def _participant(
    db: AsyncSession,
    call: VoiceCall,
    *,
    participant_type: VoiceParticipantType,
    status: VoiceParticipantStatus,
    phone: str | None = None,
    leg_id: str | None = None,
) -> VoiceParticipant:
    participant = VoiceParticipant(
        org_id=call.org_id,
        call_id=call.id,
        participant_type=participant_type,
        status=status,
        phone=phone,
        phone_masked=mask_phone(phone),
        provider_leg_id=leg_id,
    )
    db.add(participant)
    await db.flush()
    return participant


async def _set_participant(
    db: AsyncSession,
    call_id: uuid.UUID,
    participant_type: VoiceParticipantType,
    *,
    status: VoiceParticipantStatus | None = None,
    leg_id: str | None = None,
    conference_id: uuid.UUID | None = None,
    on_hold: bool | None = None,
    muted: bool | None = None,
    disconnect_reason: str | None = None,
) -> VoiceParticipant | None:
    participant = (
        await db.execute(
            select(VoiceParticipant)
            .where(VoiceParticipant.call_id == call_id, VoiceParticipant.participant_type == participant_type)
            .order_by(VoiceParticipant.created_at.desc())
        )
    ).scalars().first()
    if participant is None:
        return None
    now = utcnow()
    if status is not None:
        participant.status = status
        if status == VoiceParticipantStatus.CONNECTED and participant.connected_at is None:
            participant.connected_at = now
        if status in {VoiceParticipantStatus.DISCONNECTED, VoiceParticipantStatus.FAILED}:
            participant.disconnected_at = now
    if leg_id is not None:
        participant.provider_leg_id = leg_id
    if conference_id is not None:
        participant.conference_id = conference_id
    if on_hold is not None:
        participant.is_on_hold = on_hold
    if muted is not None:
        participant.is_muted = muted
    if disconnect_reason:
        participant.disconnect_reason = disconnect_reason[:120]
    await db.flush()
    return participant


# --------------------------------------------------------------------------- #
# Quotations
# --------------------------------------------------------------------------- #

_DECIMAL_FIELDS = {
    "unit_price",
    "quantity",
    "gst_percent",
    "freight_cost",
    "other_charges",
    "total_price",
    "moq",
}
_INT_FIELDS = {"delivery_days", "warranty_months", "credit_days"}
_BOOL_FIELDS = {"negotiable", "bulk_discount_available", "taxes_included"}


def quotation_fields(quotation: VendorQuotation | None) -> dict[str, Any]:
    """Field dict used by the conversation manager, comparison engine and summaries."""
    if quotation is None:
        return {}
    fields: dict[str, Any] = {}
    for name in QUOTATION_FIELDS:
        fields[name] = getattr(quotation, name, None)
    fields["unit"] = quotation.unit
    fields["credit_days"] = quotation.credit_days
    fields["other_charges_description"] = quotation.other_charges_description
    fields["known_total"] = known_total(fields)
    return fields


def quotation_out(quotation: VendorQuotation) -> dict[str, Any]:
    fields = quotation_fields(quotation)
    return {
        "id": str(quotation.id),
        "rfq_id": str(quotation.rfq_id),
        "vendor_id": str(quotation.vendor_id),
        "call_id": str(quotation.call_id) if quotation.call_id else None,
        "version": quotation.version,
        "is_latest": quotation.is_latest,
        "status": _ev(quotation.status),
        "source": quotation.source,
        "currency": quotation.currency,
        "unit": quotation.unit,
        **{name: _field_out(name, fields[name]) for name in QUOTATION_FIELDS},
        "credit_days": quotation.credit_days,
        "other_charges_description": quotation.other_charges_description,
        "known_total": _money_str(fields.get("known_total")),
        "not_provided": list(quotation.not_provided_json or []),
        "claims": list(quotation.claims_json or []),
        "verified": dict(quotation.verified_json or {}),
        "extraction_confidence": _dec(quotation.extraction_confidence),
        "quote_id": str(quotation.quote_id) if quotation.quote_id else None,
        "created_at": _iso(quotation.created_at),
    }


def _coerce(name: str, value: Any) -> Any:
    if value is None:
        return None
    if name in _DECIMAL_FIELDS:
        try:
            return Decimal(str(value))
        except Exception:  # noqa: BLE001
            return None
    if name in _INT_FIELDS:
        try:
            return int(Decimal(str(value)))
        except Exception:  # noqa: BLE001
            return None
    if name in _BOOL_FIELDS:
        return bool(value)
    return str(value)[:2000]


async def upsert_quotation(
    db: AsyncSession,
    call: VoiceCall,
    extraction: ExtractionResult,
    *,
    vendor_id: uuid.UUID,
    rfq_id: uuid.UUID,
    negotiation_stage: bool = False,
) -> VendorQuotation:
    """Merge newly extracted, evidenced fields into the call's quotation."""
    quotation = await _latest_quotation(db, call.id)
    if quotation is None:
        quotation = VendorQuotation(
            org_id=call.org_id,
            rfq_id=rfq_id,
            vendor_id=vendor_id,
            call_id=call.id,
            version=1,
            is_latest=True,
            status=VoiceQuotationStatus.VENDOR_CLAIMED,
            source="SIMULATED" if call.is_simulated else "VOICE",
            currency=settings.default_currency,
        )
        db.add(quotation)
        await db.flush()

    claims: list[dict[str, Any]] = list(quotation.claims_json or [])
    for name, raw_value in extraction.fields.items():
        if name not in QUOTATION_FIELDS and name not in {"unit", "credit_days", "other_charges_description"}:
            continue
        value = _coerce(name, raw_value)
        if value is None:
            continue
        previous = getattr(quotation, name, None)
        if previous == value:
            continue
        setattr(quotation, name, value)
        claims = [claim for claim in claims if claim.get("field") != name]
        claims.append(
            {
                "field": name,
                "value": _dec(value) if isinstance(value, Decimal) else value,
                "evidence": extraction.evidence.get(name, ""),
                "confidence": extraction.confidence.get(name, 0.5),
                "source": "vendor_voice",
                "captured_at": utcnow().isoformat(),
            }
        )
        if previous is not None and name == "unit_price" and negotiation_stage:
            await record_negotiation_event(
                db,
                call,
                quotation,
                event_type=VoiceNegotiationEventType.PRICE_AGREED,
                field_name=name,
                previous_value=_dec(previous),
                new_value=_dec(value),
                proposed_by=VoiceParticipantType.VENDOR,
                accepted=True,
                notes="Vendor restated the unit price during negotiation",
            )
        elif previous is not None and negotiation_stage:
            await record_negotiation_event(
                db,
                call,
                quotation,
                event_type=VoiceNegotiationEventType.OTHER_TERM_CHANGED,
                field_name=name,
                previous_value=_dec(previous) if isinstance(previous, Decimal) else str(previous),
                new_value=_dec(value) if isinstance(value, Decimal) else str(value),
                proposed_by=VoiceParticipantType.VENDOR,
                accepted=True,
            )

    quotation.claims_json = claims
    fields = quotation_fields(quotation)
    quotation.not_provided_json = not_provided(fields)
    quotation.extraction_confidence = Decimal(str(extraction.overall_confidence or quotation.extraction_confidence or 0))
    await db.flush()
    return quotation


async def record_negotiation_event(
    db: AsyncSession,
    call: VoiceCall,
    quotation: VendorQuotation | None,
    *,
    event_type: VoiceNegotiationEventType,
    field_name: str,
    previous_value: str | None = None,
    new_value: str | None = None,
    proposed_by: VoiceParticipantType = VoiceParticipantType.AI_AGENT,
    accepted: bool | None = None,
    notes: str | None = None,
) -> VoiceNegotiationEvent:
    event = VoiceNegotiationEvent(
        org_id=call.org_id,
        call_id=call.id,
        quotation_id=quotation.id if quotation else None,
        event_type=event_type,
        field_name=field_name,
        previous_value=previous_value,
        new_value=new_value,
        proposed_by=proposed_by,
        accepted=accepted,
        notes=notes,
    )
    db.add(event)
    await db.flush()
    return event


# --------------------------------------------------------------------------- #
# Conversation context
# --------------------------------------------------------------------------- #


def build_context(bundle: dict[str, Any], call: VoiceCall) -> CallContext:
    campaign: VoiceCampaign = bundle["campaign"]
    rfq: Rfq = bundle["rfq"]
    vendor: Vendor = bundle["vendor"]
    org: Organization = bundle["org"]
    buyer: User | None = bundle["buyer"]
    quotation: VendorQuotation | None = bundle["quotation"]
    requirements = campaign.requirements_json or {}
    ctx = CallContext(
        agent_name=campaign.agent_name,
        language=campaign.language,
        org_name=org.name,
        item_name=rfq.item_name,
        quantity=format(Decimal(str(rfq.quantity)).normalize(), "f") if rfq.quantity is not None else "",
        unit=rfq.unit,
        specs=rfq.specs,
        deadline=rfq.deadline.isoformat() if rfq.deadline else None,
        delivery_location=requirements.get("delivery_location") or requirements.get("city"),
        requirements=requirements,
        target_unit_price=campaign.target_unit_price,
        vendor_name=vendor.company_name,
        vendor_contact=vendor.contact_name,
        buyer_name=buyer.full_name if buyer else "the buyer",
        recording_enabled=settings.voice_recording_enabled,
        quotation=quotation_fields(quotation),
        verified_fields=dict((quotation.verified_json or {}) if quotation else {}),
    )
    ctx.load_state(call.conversation_state_json)
    return ctx


# --------------------------------------------------------------------------- #
# Campaign lifecycle
# --------------------------------------------------------------------------- #


async def preview_vendors(
    db: AsyncSession, *, org_id: uuid.UUID, rfq_id: uuid.UUID, category: str | None = None, city: str | None = None
) -> list[dict[str, Any]]:
    rfq = await load_rfq_for_org(db, org_id=org_id, rfq_id=rfq_id)
    return await discover_vendors(db, org_id=org_id, rfq=rfq, category=category, city=city)


async def create_campaign(
    db: AsyncSession,
    *,
    org: Organization,
    user: User,
    rfq_id: uuid.UUID,
    vendor_ids: list[uuid.UUID],
    buyer_phone: str | None = None,
    language: str | None = None,
    max_vendors: int = 3,
    target_unit_price: Decimal | None = None,
    requirements: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    ip_address: str | None = None,
) -> VoiceCampaign:
    """Create a campaign. Idempotent per `(org, Idempotency-Key)`."""
    if idempotency_key:
        existing = (
            await db.execute(
                select(VoiceCampaign).where(
                    VoiceCampaign.org_id == org.id, VoiceCampaign.idempotency_key == idempotency_key
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    rfq = await load_rfq_for_org(db, org_id=org.id, rfq_id=rfq_id)
    if rfq.status in {RfqStatus.CANCELLED, RfqStatus.CLOSED, RfqStatus.PO_ISSUED}:
        raise conflict(f"RFQ {rfq.rfq_code} is {rfq.status.value}; voice campaigns are not allowed", code="RFQ_CLOSED")

    discovery = await discover_vendors(db, org_id=org.id, rfq=rfq)
    eligible = {row["vendor_id"]: row for row in discovery if row["eligible"]}
    chosen: list[dict[str, Any]] = []
    fields: dict[str, str] = {}
    for vendor_id in dict.fromkeys(vendor_ids):
        row = eligible.get(str(vendor_id))
        if row is None:
            reason = next(
                (item["exclusion_reason"] for item in discovery if item["vendor_id"] == str(vendor_id)),
                "Vendor is not part of this organisation",
            )
            fields[str(vendor_id)] = reason or "Vendor is not eligible"
            continue
        chosen.append(row)
    if fields:
        raise unprocessable("One or more vendors cannot be called", fields=fields, code="VENDOR_NOT_CALLABLE")
    if not chosen:
        raise bad_request("Select at least one eligible vendor", code="NO_VENDORS_SELECTED")
    if len(chosen) > max_vendors:
        raise bad_request(f"A campaign can call at most {max_vendors} vendors", code="TOO_MANY_VENDORS")

    phone = normalise_e164(buyer_phone) if buyer_phone else user.phone
    if buyer_phone and not phone:
        raise unprocessable("Buyer phone number is not a valid E.164 number", fields={"buyer_phone": "invalid"}, code="INVALID_PHONE")
    verified = bool(phone) and (
        user.phone is not None and user.phone == phone and user.phone_verified_at is not None
    )

    campaign = VoiceCampaign(
        org_id=org.id,
        rfq_id=rfq.id,
        created_by=user.id,
        buyer_user_id=user.id,
        status=VoiceCampaignStatus.READY if verified else VoiceCampaignStatus.DRAFT,
        language=(language or settings.voice_agent_language),
        agent_name=settings.voice_agent_name,
        buyer_phone=phone,
        buyer_phone_masked=mask_phone(phone),
        buyer_phone_verified=verified,
        max_vendors=max_vendors,
        vendor_selection_json=chosen,
        requirements_json=requirements or rfq.requirements_json or {},
        target_unit_price=target_unit_price if target_unit_price is not None else rfq.target_unit_price,
        idempotency_key=idempotency_key,
    )
    db.add(campaign)
    # The buyer requirements live on the existing RFQ record — no second source of truth.
    if requirements:
        rfq.requirements_json = {**(rfq.requirements_json or {}), **requirements}
    if target_unit_price is not None:
        rfq.target_unit_price = target_unit_price
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise conflict("A campaign with this idempotency key already exists", code="DUPLICATE_CAMPAIGN") from exc

    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CAMPAIGN_CREATED,
        entity_type="voice_campaign",
        entity_id=campaign.id,
        metadata={
            "rfq_id": str(rfq.id),
            "rfq_code": rfq.rfq_code,
            "vendors": [row["vendor_id"] for row in chosen],
            "language": campaign.language,
            "is_mock_provider": provider().name == "mock",
        },
        ip_address=ip_address,
    )
    await db.flush()
    return campaign


async def _active_call_count(db: AsyncSession, org_id: uuid.UUID) -> int:
    return int(
        (
            await db.execute(
                select(func.count()).select_from(VoiceCall).where(VoiceCall.org_id == org_id, VoiceCall.status.in_(ACTIVE_STATUSES))
            )
        ).scalar_one()
    )


async def start_campaign(
    db: AsyncSession,
    *,
    org: Organization,
    user: User,
    campaign: VoiceCampaign,
    confirm: bool,
    ip_address: str | None = None,
) -> VoiceCampaign:
    """Authorise and start dialling. Requires explicit `confirm=True`."""
    if not confirm:
        raise bad_request(
            "Explicit confirmation is required before any call is placed", code="CONFIRMATION_REQUIRED"
        )
    if campaign.status not in {VoiceCampaignStatus.DRAFT, VoiceCampaignStatus.READY, VoiceCampaignStatus.PAUSED}:
        raise conflict(f"Campaign is {campaign.status.value} and cannot be started", code="CAMPAIGN_NOT_STARTABLE")
    if not settings.voice_is_enabled:
        raise service_unavailable("Voice procurement is disabled", code="VOICE_DISABLED")
    telephony = provider()
    missing = telephony.missing_credentials()
    if missing:
        raise service_unavailable(
            f"Telephony provider is not configured: {', '.join(missing)}", code="PROVIDER_NOT_CONFIGURED"
        )
    if not (telephony.supports_hold and telephony.supports_conference and telephony.supports_vendor_hold_during_buyer_call):
        raise service_unavailable(
            "The selected telephony provider cannot keep the vendor on hold while the buyer is called",
            code="PROVIDER_UNSUPPORTED",
        )
    if settings.voice_speech_mode == "provider" and not telephony.supports_speech_turns:
        raise service_unavailable(
            f"{telephony.name} has no speech recognition; set VOICE_SPEECH_MODE=media_stream",
            code="SPEECH_MODE_UNSUPPORTED",
        )
    if settings.voice_speech_mode == "media_stream" and not telephony.supports_media_stream:
        raise service_unavailable(f"{telephony.name} has no media stream", code="SPEECH_MODE_UNSUPPORTED")
    if not campaign.buyer_phone or not campaign.buyer_phone_verified:
        raise conflict("The buyer callback number must be verified before calling", code="BUYER_PHONE_NOT_VERIFIED")
    if not calling_window_open():
        raise conflict(
            f"Calls are only placed between {settings.voice_calling_window_start}:00 and "
            f"{settings.voice_calling_window_end}:00 {settings.voice_timezone}",
            code="OUTSIDE_CALLING_WINDOW",
        )

    now = utcnow()
    recent_starts = int(
        (
            await db.execute(
                select(func.count())
                .select_from(VoiceCampaign)
                .where(
                    VoiceCampaign.org_id == org.id,
                    VoiceCampaign.started_at.is_not(None),
                    VoiceCampaign.started_at >= now - timedelta(hours=1),
                )
            )
        ).scalar_one()
    )
    if recent_starts >= settings.voice_campaign_start_limit_per_hour:
        raise _rate_limited("Too many campaigns started in the last hour")
    calls_today = int(
        (
            await db.execute(
                select(func.count())
                .select_from(VoiceCall)
                .where(VoiceCall.org_id == org.id, VoiceCall.created_at >= now - timedelta(days=1))
            )
        ).scalar_one()
    )
    if calls_today >= settings.voice_daily_call_limit:
        raise _rate_limited("Daily voice call limit reached for this organisation")

    rfq = await load_rfq_for_org(db, org_id=org.id, rfq_id=campaign.rfq_id)
    if rfq.status in {RfqStatus.CANCELLED, RfqStatus.CLOSED, RfqStatus.PO_ISSUED}:
        raise conflict(f"RFQ {rfq.rfq_code} is {rfq.status.value}", code="RFQ_CLOSED")

    resumed = campaign.status == VoiceCampaignStatus.PAUSED
    campaign.status = VoiceCampaignStatus.RUNNING
    campaign.started_at = campaign.started_at or now
    campaign.paused_at = None

    existing = {
        call.vendor_id: call
        for call in (
            await db.execute(select(VoiceCall).where(VoiceCall.org_id == org.id, VoiceCall.rfq_id == rfq.id))
        ).scalars().all()
    }
    scheduled = 0
    for row in campaign.vendor_selection_json or []:
        vendor_id = uuid.UUID(row["vendor_id"])
        call = existing.get(vendor_id)
        if call is not None and call.status in TERMINAL_STATUSES:
            logger.info("voice_skip_vendor reason=already_called vendor_id=%s", vendor_id)
            continue
        if call is None:
            vendor = (await db.execute(select(Vendor).where(Vendor.id == vendor_id))).scalar_one()
            if not vendor.phone or not vendor.voice_consent:
                logger.info("voice_skip_vendor reason=not_callable vendor_id=%s", vendor_id)
                continue
            call = VoiceCall(
                org_id=org.id,
                campaign_id=campaign.id,
                rfq_id=rfq.id,
                vendor_id=vendor_id,
                buyer_user_id=campaign.buyer_user_id,
                status=VoiceCallStatus.PENDING,
                provider=telephony.name,
                is_simulated=telephony.name == "mock",
                attempt_number=1,
                max_attempts=settings.voice_max_call_attempts,
                vendor_phone=vendor.phone,
                vendor_phone_masked=vendor.phone_masked or mask_phone(vendor.phone),
                buyer_phone=campaign.buyer_phone,
                buyer_phone_masked=campaign.buyer_phone_masked,
                buyer_decision=VoiceBuyerDecision.PENDING,
                recording_consent=VoiceConsentStatus.NOT_OBTAINED,
            )
            db.add(call)
            try:
                await db.flush()
            except IntegrityError as exc:
                await db.rollback()
                raise conflict("A vendor cannot be called twice for the same RFQ", code="DUPLICATE_VENDOR_CALL") from exc
        if call.status == VoiceCallStatus.PENDING:
            await voice_jobs.enqueue_job(
                db,
                org_id=org.id,
                job_type=VoiceJobType.START_VENDOR_CALL,
                call_id=call.id,
                campaign_id=campaign.id,
                run_at=now + timedelta(seconds=5 * scheduled),
            )
            scheduled += 1

    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CAMPAIGN_RESUMED if resumed else AuditAction.VOICE_CAMPAIGN_STARTED,
        entity_type="voice_campaign",
        entity_id=campaign.id,
        metadata={"rfq_id": str(rfq.id), "calls_scheduled": scheduled, "provider": telephony.name},
        ip_address=ip_address,
    )
    await db.flush()
    return campaign


async def pause_campaign(
    db: AsyncSession, *, org: Organization, user: User, campaign: VoiceCampaign, ip_address: str | None = None
) -> VoiceCampaign:
    if campaign.status != VoiceCampaignStatus.RUNNING:
        raise conflict("Only a running campaign can be paused", code="CAMPAIGN_NOT_RUNNING")
    campaign.status = VoiceCampaignStatus.PAUSED
    campaign.paused_at = utcnow()
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CAMPAIGN_PAUSED,
        entity_type="voice_campaign",
        entity_id=campaign.id,
        ip_address=ip_address,
    )
    await db.flush()
    return campaign


async def cancel_campaign(
    db: AsyncSession,
    *,
    org: Organization,
    user: User,
    campaign: VoiceCampaign,
    reason: str | None = None,
    ip_address: str | None = None,
) -> VoiceCampaign:
    if campaign.status in {VoiceCampaignStatus.CANCELLED, VoiceCampaignStatus.COMPLETED}:
        raise conflict(f"Campaign is already {campaign.status.value}", code="CAMPAIGN_FINISHED")
    campaign.status = VoiceCampaignStatus.CANCELLED
    campaign.cancelled_at = utcnow()
    campaign.cancel_reason = (reason or "Cancelled by user")[:500]
    calls = (
        await db.execute(
            select(VoiceCall).where(VoiceCall.campaign_id == campaign.id, VoiceCall.status.notin_(TERMINAL_STATUSES))
        )
    ).scalars().all()
    for call in calls:
        await finalize_call(db, call, status=VoiceCallStatus.CANCELLED, outcome="campaign_cancelled", failure_code="campaign_cancelled")
    jobs = (
        await db.execute(
            select(VoiceJob).where(VoiceJob.campaign_id == campaign.id, VoiceJob.status == VoiceJobStatus.PENDING)
        )
    ).scalars().all()
    for job in jobs:
        job.status = VoiceJobStatus.CANCELLED
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CAMPAIGN_CANCELLED,
        entity_type="voice_campaign",
        entity_id=campaign.id,
        metadata={"reason": campaign.cancel_reason, "calls_cancelled": len(calls)},
        ip_address=ip_address,
    )
    await db.flush()
    return campaign


async def list_campaigns(
    db: AsyncSession, *, org_id: uuid.UUID, limit: int, offset: int, status: str | None = None
) -> tuple[list[VoiceCampaign], int]:
    stmt = select(VoiceCampaign).where(VoiceCampaign.org_id == org_id)
    count_stmt = select(func.count()).select_from(VoiceCampaign).where(VoiceCampaign.org_id == org_id)
    if status:
        stmt = stmt.where(VoiceCampaign.status == VoiceCampaignStatus(status))
        count_stmt = count_stmt.where(VoiceCampaign.status == VoiceCampaignStatus(status))
    rows = (
        await db.execute(stmt.order_by(VoiceCampaign.created_at.desc()).limit(limit).offset(offset))
    ).scalars().all()
    total = int((await db.execute(count_stmt)).scalar_one())
    return list(rows), total


def campaign_out(campaign: VoiceCampaign) -> dict[str, Any]:
    return {
        "id": str(campaign.id),
        "rfq_id": str(campaign.rfq_id),
        "status": _ev(campaign.status),
        "language": campaign.language,
        "agent_name": campaign.agent_name,
        "buyer_phone_masked": campaign.buyer_phone_masked,
        "buyer_phone_verified": campaign.buyer_phone_verified,
        "max_vendors": campaign.max_vendors,
        "vendors": list(campaign.vendor_selection_json or []),
        "requirements": dict(campaign.requirements_json or {}),
        "target_unit_price": _money_str(campaign.target_unit_price),
        "started_at": _iso(campaign.started_at),
        "paused_at": _iso(campaign.paused_at),
        "completed_at": _iso(campaign.completed_at),
        "cancelled_at": _iso(campaign.cancelled_at),
        "cancel_reason": campaign.cancel_reason,
        "summary": dict(campaign.summary_json or {}),
        "created_at": _iso(campaign.created_at),
    }


async def campaign_detail(db: AsyncSession, *, org_id: uuid.UUID, campaign_id: uuid.UUID) -> dict[str, Any]:
    campaign = await load_campaign(db, org_id=org_id, campaign_id=campaign_id)
    calls = (
        await db.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id).order_by(VoiceCall.created_at))
    ).scalars().all()
    rfq = (await db.execute(select(Rfq).where(Rfq.id == campaign.rfq_id))).scalar_one()
    vendor_names = {
        vendor.id: vendor.company_name
        for vendor in (await db.execute(select(Vendor).where(Vendor.id.in_([call.vendor_id for call in calls])))).scalars().all()
    }
    return {
        **campaign_out(campaign),
        "rfq": {
            "id": str(rfq.id),
            "rfq_code": rfq.rfq_code,
            "title": rfq.title,
            "item_name": rfq.item_name,
            "quantity": _dec(rfq.quantity),
            "unit": rfq.unit,
            "deadline": rfq.deadline.isoformat() if rfq.deadline else None,
            "status": _ev(rfq.status),
        },
        "calls": [await call_out(db, call, vendor_name=vendor_names.get(call.vendor_id)) for call in calls],
    }


# --------------------------------------------------------------------------- #
# Call views
# --------------------------------------------------------------------------- #


async def call_out(db: AsyncSession, call: VoiceCall, *, vendor_name: str | None = None) -> dict[str, Any]:
    conference = await _conference_for_call(db, call.id)
    participants = (
        await db.execute(select(VoiceParticipant).where(VoiceParticipant.call_id == call.id))
    ).scalars().all()
    if vendor_name is None:
        vendor = (await db.execute(select(Vendor).where(Vendor.id == call.vendor_id))).scalar_one_or_none()
        vendor_name = vendor.company_name if vendor else None
    return {
        "id": str(call.id),
        "campaign_id": str(call.campaign_id),
        "rfq_id": str(call.rfq_id),
        "vendor_id": str(call.vendor_id),
        "vendor_name": vendor_name,
        "status": _ev(call.status),
        "provider": call.provider,
        "is_simulated": call.is_simulated,
        "attempt_number": call.attempt_number,
        "max_attempts": call.max_attempts,
        "vendor_phone_masked": call.vendor_phone_masked,
        "buyer_phone_masked": call.buyer_phone_masked,
        "vendor_connected_at": _iso(call.vendor_connected_at),
        "hold_started_at": _iso(call.hold_started_at),
        "hold_deadline_at": _iso(call.hold_deadline_at),
        "buyer_called_at": _iso(call.buyer_called_at),
        "buyer_connected_at": _iso(call.buyer_connected_at),
        "conference_started_at": _iso(call.conference_started_at),
        "ended_at": _iso(call.ended_at),
        "duration_seconds": call.duration_seconds,
        "failure_code": call.failure_code,
        "failure_reason": call.failure_reason,
        "outcome": call.outcome,
        "buyer_decision": call.buyer_decision.value,
        "buyer_decision_at": _iso(call.buyer_decision_at),
        "buyer_decision_notes": call.buyer_decision_notes,
        "recording_consent": call.recording_consent.value,
        "negotiation_outcome": dict(call.negotiation_outcome_json or {}),
        "procurement_summary": dict(call.procurement_summary_json or {}),
        "transcript_summary": call.transcript_summary,
        "next_retry_at": _iso(call.next_retry_at),
        "conference": (
            {
                "id": str(conference.id),
                "status": _ev(conference.status),
                "provider_conference_id": conference.provider_conference_id,
                "ai_enabled": conference.ai_enabled,
                "ai_muted": conference.ai_muted,
                "hold_started_at": _iso(conference.hold_started_at),
                "hold_deadline_at": _iso(conference.hold_deadline_at),
                "buyer_joined_at": _iso(conference.buyer_joined_at),
                "ended_at": _iso(conference.ended_at),
                "end_reason": conference.end_reason,
                "failure_reason": conference.failure_reason,
            }
            if conference
            else None
        ),
        "participants": [
            {
                "id": str(participant.id),
                "type": participant.participant_type.value,
                "status": _ev(participant.status),
                "phone_masked": participant.phone_masked,
                "is_muted": participant.is_muted,
                "is_on_hold": participant.is_on_hold,
                "connected_at": _iso(participant.connected_at),
                "disconnected_at": _iso(participant.disconnected_at),
            }
            for participant in participants
        ],
        "created_at": _iso(call.created_at),
    }


async def list_calls(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    limit: int,
    offset: int,
    status: str | None = None,
    campaign_id: uuid.UUID | None = None,
    rfq_id: uuid.UUID | None = None,
) -> tuple[list[VoiceCall], int]:
    stmt = select(VoiceCall).where(VoiceCall.org_id == org_id)
    count_stmt = select(func.count()).select_from(VoiceCall).where(VoiceCall.org_id == org_id)
    if status:
        stmt = stmt.where(VoiceCall.status == VoiceCallStatus(status))
        count_stmt = count_stmt.where(VoiceCall.status == VoiceCallStatus(status))
    if campaign_id:
        stmt = stmt.where(VoiceCall.campaign_id == campaign_id)
        count_stmt = count_stmt.where(VoiceCall.campaign_id == campaign_id)
    if rfq_id:
        stmt = stmt.where(VoiceCall.rfq_id == rfq_id)
        count_stmt = count_stmt.where(VoiceCall.rfq_id == rfq_id)
    rows = (await db.execute(stmt.order_by(VoiceCall.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    total = int((await db.execute(count_stmt)).scalar_one())
    return list(rows), total


async def get_transcript(
    db: AsyncSession, *, org_id: uuid.UUID, call_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    call = await load_call(db, org_id=org_id, call_id=call_id)
    rows = (
        await db.execute(select(VoiceTranscript).where(VoiceTranscript.call_id == call.id).order_by(VoiceTranscript.sequence))
    ).scalars().all()
    await log_audit(
        db,
        org_id=org_id,
        user_id=user_id,
        action=AuditAction.VOICE_TRANSCRIPT_ACCESSED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"utterances": len(rows)},
    )
    return [
        {
            "id": str(row.id),
            "sequence": row.sequence,
            "speaker": row.speaker.value,
            "text": row.text,
            "language": row.language,
            "confidence": _dec(row.confidence),
            "source": row.source,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


# --------------------------------------------------------------------------- #
# Outbound dialling
# --------------------------------------------------------------------------- #


async def start_vendor_call(db: AsyncSession, call: VoiceCall) -> None:
    """Dial the vendor leg (job handler body)."""
    telephony = provider()
    if call.status != VoiceCallStatus.PENDING:
        return
    campaign = (await db.execute(select(VoiceCampaign).where(VoiceCampaign.id == call.campaign_id))).scalar_one()
    if campaign.status != VoiceCampaignStatus.RUNNING:
        logger.info("voice_start_skipped reason=campaign_%s call_id=%s", campaign.status.value, call.id)
        return
    if not call.vendor_phone:
        _transition(call, VoiceCallStatus.FAILED, reason="vendor phone missing")
        call.failure_code = "vendor_phone_missing"
        return
    if not calling_window_open():
        _transition(call, VoiceCallStatus.FAILED, reason="outside calling window")
        call.failure_code = "outside_calling_window"
        return
    if await _active_call_count(db, call.org_id) >= settings.voice_max_concurrent_calls:
        await voice_jobs.enqueue_job(
            db,
            org_id=call.org_id,
            job_type=VoiceJobType.START_VENDOR_CALL,
            call_id=call.id,
            campaign_id=call.campaign_id,
            run_at=utcnow() + timedelta(seconds=30),
        )
        logger.info("voice_start_deferred reason=concurrency call_id=%s", call.id)
        return

    call.provider = telephony.name
    call.is_simulated = telephony.name == "mock"
    _transition(call, VoiceCallStatus.INITIATING, reason="dial_vendor")
    await _participant(db, call, participant_type=VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.DIALING, phone=call.vendor_phone)
    await _participant(db, call, participant_type=VoiceParticipantType.AI_AGENT, status=VoiceParticipantStatus.PENDING)
    try:
        placed = await telephony.place_call(
            call.vendor_phone,
            url=leg_url(call.id, "VENDOR"),
            status_callback=webhook_url(call.id),
            ring_timeout=settings.voice_call_timeout,
            metadata={"call_id": str(call.id), "role": "VENDOR"},
        )
    except TelephonyError as exc:
        await _dial_failed(db, call, exc.code, exc.message, retryable=exc.retryable)
        return
    call.vendor_leg_id = placed.provider_call_id
    await _set_participant(db, call.id, VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.RINGING, leg_id=placed.provider_call_id)
    _transition(call, VoiceCallStatus.RINGING_VENDOR, reason="vendor_ringing")
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.buyer_user_id,
        action=AuditAction.VOICE_CALL_STARTED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"provider": telephony.name, "vendor_id": str(call.vendor_id), "is_simulated": call.is_simulated},
    )
    await db.flush()


async def _dial_failed(db: AsyncSession, call: VoiceCall, code: str, message: str, *, retryable: bool) -> None:
    call.failure_code = code
    _transition(call, VoiceCallStatus.FAILED, reason=f"{code}: {message}"[:300])
    if retryable and call.attempt_number < call.max_attempts:
        call.next_retry_at = utcnow() + timedelta(seconds=settings.voice_retry_delay_seconds)
        await voice_jobs.enqueue_job(
            db,
            org_id=call.org_id,
            job_type=VoiceJobType.RETRY_CALL,
            call_id=call.id,
            campaign_id=call.campaign_id,
            run_at=call.next_retry_at,
            max_attempts=1,
        )
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.buyer_user_id,
        action=AuditAction.VOICE_CALL_FAILED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"code": code, "retryable": retryable, "attempt": call.attempt_number},
    )
    await db.flush()


async def place_buyer_call(db: AsyncSession, call: VoiceCall) -> None:
    """Dial the buyer while the vendor waits on hold (job handler body)."""
    telephony = provider()
    if call.status != VoiceCallStatus.WAITING_FOR_BUYER:
        return
    campaign = (await db.execute(select(VoiceCampaign).where(VoiceCampaign.id == call.campaign_id))).scalar_one()
    if campaign.status != VoiceCampaignStatus.RUNNING:
        logger.info("voice_buyer_call_skipped reason=campaign_%s call_id=%s", campaign.status.value, call.id)
        return
    phone = call.buyer_phone or campaign.buyer_phone
    if not phone:
        await _buyer_unavailable(db, call, "buyer_phone_missing")
        return
    if not calling_window_open():
        await _buyer_unavailable(db, call, "outside_calling_window")
        return
    _transition(call, VoiceCallStatus.CALLING_BUYER, reason="dial_buyer")
    await _participant(db, call, participant_type=VoiceParticipantType.BUYER, status=VoiceParticipantStatus.DIALING, phone=phone)
    try:
        placed = await telephony.place_call(
            phone,
            url=leg_url(call.id, "BUYER"),
            status_callback=webhook_url(call.id),
            ring_timeout=settings.voice_call_timeout,
            metadata={"call_id": str(call.id), "role": "BUYER"},
        )
    except TelephonyError as exc:
        await _buyer_unavailable(db, call, exc.code)
        return
    call.buyer_leg_id = placed.provider_call_id
    await _set_participant(db, call.id, VoiceParticipantType.BUYER, status=VoiceParticipantStatus.RINGING, leg_id=placed.provider_call_id)
    await db.flush()


async def _buyer_unavailable(db: AsyncSession, call: VoiceCall, reason: str) -> None:
    """The buyer could not be reached: release the vendor politely and request a callback."""
    logger.info("voice_buyer_unavailable call_id=%s reason=%s", call.id, reason)
    call.failure_code = reason
    await _release_vendor(db, call, reason="buyer_unavailable")
    _transition(call, VoiceCallStatus.CALLBACK_REQUIRED, reason=reason)
    call.outcome = "callback_required"
    await _summarize(db, call)
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.buyer_user_id,
        action=AuditAction.VOICE_CALL_FAILED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"code": reason, "stage": "buyer_call"},
    )
    await db.flush()


# --------------------------------------------------------------------------- #
# Hold, conference, release
# --------------------------------------------------------------------------- #


async def _ensure_conference(db: AsyncSession, call: VoiceCall) -> VoiceConference:
    conference = await _conference_for_call(db, call.id)
    if conference is not None:
        return conference
    telephony = provider()
    name = f"vendora-voice-{call.id}"
    created = await telephony.create_conference(name)
    conference = VoiceConference(
        org_id=call.org_id,
        call_id=call.id,
        provider=telephony.name,
        provider_conference_id=created.provider_conference_id,
        status=VoiceConferenceStatus.CREATED,
        ai_enabled=True,
        ai_muted=True,
    )
    db.add(conference)
    await db.flush()
    return conference


async def move_vendor_to_hold(db: AsyncSession, call: VoiceCall) -> None:
    """Put the vendor on the conference bridge, on hold, without disconnecting them."""
    telephony = provider()
    if call.status not in {VoiceCallStatus.VENDOR_CONNECTED, VoiceCallStatus.AI_NEGOTIATING}:
        return
    if not call.vendor_leg_id:
        _transition(call, VoiceCallStatus.FAILED, reason="vendor leg missing")
        call.failure_code = "vendor_leg_missing"
        return
    try:
        conference = await _ensure_conference(db, call)
        await telephony.join_conference(
            call.vendor_leg_id,
            conference.provider_conference_id,
            ConferenceJoinOptions(
                start_on_enter=False,
                end_on_exit=True,
                hold=True,
                hold_url=hold_music_url(),
            ),
        )
    except TelephonyError as exc:
        logger.error("voice_hold_failed call_id=%s code=%s", call.id, exc.code)
        conference = await _conference_for_call(db, call.id)
        if conference:
            conference.status = VoiceConferenceStatus.FAILED
            conference.failure_reason = f"{exc.code}: {exc.message}"[:500]
        call.failure_code = "hold_failed"
        _transition(call, VoiceCallStatus.FAILED, reason=f"hold_failed: {exc.code}")
        await telephony.hangup(call.vendor_leg_id)
        await db.flush()
        return

    now = utcnow()
    conference.status = VoiceConferenceStatus.VENDOR_ON_HOLD
    conference.hold_started_at = now
    conference.hold_deadline_at = now + timedelta(seconds=settings.voice_hold_timeout)
    await _set_participant(
        db, call.id, VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.ON_HOLD, conference_id=conference.id, on_hold=True
    )
    _transition(call, VoiceCallStatus.WAITING_FOR_BUYER, reason="vendor_on_hold")
    await voice_jobs.enqueue_job(
        db, org_id=call.org_id, job_type=VoiceJobType.PLACE_BUYER_CALL, call_id=call.id, campaign_id=call.campaign_id
    )
    await voice_jobs.enqueue_job(
        db,
        org_id=call.org_id,
        job_type=VoiceJobType.HOLD_TIMEOUT,
        call_id=call.id,
        campaign_id=call.campaign_id,
        run_at=call.hold_deadline_at or (now + timedelta(seconds=settings.voice_hold_timeout)),
        max_attempts=1,
    )
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.buyer_user_id,
        action=AuditAction.VOICE_CONFERENCE_STARTED,
        entity_type="voice_conference",
        entity_id=conference.id,
        metadata={"call_id": str(call.id), "hold_timeout": settings.voice_hold_timeout},
    )
    await db.flush()


async def _release_vendor(db: AsyncSession, call: VoiceCall, *, reason: str) -> None:
    """Tell the vendor what happened and end their leg (never a silent drop)."""
    telephony = provider()
    if not call.vendor_leg_id:
        return
    bundle = await _bundle(db, call)
    ctx = build_context(bundle, call)
    turn = await manager.release_vendor(ctx, reason=reason)
    await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
    try:
        await telephony.announce_and_end(call.vendor_leg_id, turn.say, language=bundle["campaign"].language)
    except TelephonyError as exc:
        logger.warning("voice_release_vendor_failed call_id=%s code=%s", call.id, exc.code)
        try:
            await telephony.hangup(call.vendor_leg_id)
        except TelephonyError:
            logger.warning("voice_release_vendor_hangup_failed call_id=%s", call.id)
    await _set_participant(
        db, call.id, VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.DISCONNECTED, disconnect_reason=reason
    )
    conference = await _conference_for_call(db, call.id)
    if conference and conference.status not in {VoiceConferenceStatus.COMPLETED, VoiceConferenceStatus.CANCELLED}:
        conference.status = VoiceConferenceStatus.COMPLETED
        conference.ended_at = utcnow()
        conference.end_reason = reason


async def join_buyer_to_conference(db: AsyncSession, call: VoiceCall) -> None:
    """Connect the buyer to the SAME bridge after explicit approval."""
    telephony = provider()
    if call.status != VoiceCallStatus.BUYER_CONNECTED:
        logger.warning("voice_join_denied call_id=%s status=%s", call.id, call.status.value)
        return
    conference = await _conference_for_call(db, call.id)
    if conference is None or not call.buyer_leg_id:
        await _conference_failed(db, call, "conference_missing")
        return
    await record_consent(
        db,
        call,
        consent_type=VoiceConsentType.CONFERENCE_JOIN,
        status=VoiceConsentStatus.GRANTED,
        evidence_text="Buyer approved joining the conference on the call",
        user_id=call.buyer_user_id,
    )
    await record_consent(
        db,
        call,
        consent_type=VoiceConsentType.BUYER_OPT_IN,
        status=VoiceConsentStatus.GRANTED,
        evidence_text="Buyer explicitly approved connecting with the vendor",
        user_id=call.buyer_user_id,
    )
    call.buyer_decision = VoiceBuyerDecision.APPROVED
    call.buyer_decision_at = utcnow()
    try:
        await telephony.join_conference(
            call.buyer_leg_id,
            conference.provider_conference_id,
            ConferenceJoinOptions(start_on_enter=True, end_on_exit=True),
        )
        if call.vendor_leg_id:
            await telephony.unhold(call.vendor_leg_id, conference_id=conference.provider_conference_id)
        await _ensure_ai_participant(db, call, conference)
    except TelephonyError as exc:
        logger.error("voice_conference_join_failed call_id=%s code=%s", call.id, exc.code)
        await _conference_failed(db, call, f"{exc.code}: {exc.message}"[:300])
        return

    now = utcnow()
    conference.status = VoiceConferenceStatus.ACTIVE
    conference.buyer_joined_at = now
    conference.hold_deadline_at = None
    await _set_participant(
        db, call.id, VoiceParticipantType.BUYER, status=VoiceParticipantStatus.CONNECTED, conference_id=conference.id, on_hold=False
    )
    await _set_participant(
        db, call.id, VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.CONNECTED, conference_id=conference.id, on_hold=False
    )
    if not _transition(call, VoiceCallStatus.CONFERENCE_ACTIVE, reason="buyer_joined"):
        return
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.buyer_user_id,
        action=AuditAction.VOICE_BUYER_APPROVED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"conference_id": str(conference.id)},
    )
    await db.flush()


async def _conference_failed(db: AsyncSession, call: VoiceCall, reason: str) -> None:
    """The bridge could not be established: report it honestly, never as connected."""
    telephony = provider()
    conference = await _conference_for_call(db, call.id)
    if conference:
        conference.status = VoiceConferenceStatus.FAILED
        conference.failure_reason = reason[:500]
        conference.ended_at = utcnow()
    call.failure_code = "conference_failed"
    if call.buyer_leg_id:
        try:
            await telephony.announce_and_end(
                call.buyer_leg_id,
                "We could not connect the conference. We will call you back. Thank you.",
                language=settings.voice_agent_language,
            )
        except TelephonyError:
            logger.warning("voice_conference_failed_announce_error call_id=%s", call.id)
    await _release_vendor(db, call, reason="conference_failed")
    _transition(call, VoiceCallStatus.CALLBACK_REQUIRED, reason=f"conference_failed: {reason}"[:300])
    call.outcome = "conference_failed"
    await _summarize(db, call)
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.buyer_user_id,
        action=AuditAction.VOICE_CALL_FAILED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"code": "conference_failed", "reason": reason[:200]},
    )
    await db.flush()


async def _ensure_ai_participant(db: AsyncSession, call: VoiceCall, conference: VoiceConference) -> None:
    """Bring the AI onto the bridge, muted by default."""
    telephony = provider()
    if settings.voice_speech_mode == "media_stream":
        # The bot already owns the vendor leg's audio stream; it speaks into the bridge.
        call.ai_leg_id = call.vendor_leg_id
        await _set_participant(
            db, call.id, VoiceParticipantType.AI_AGENT, status=VoiceParticipantStatus.CONNECTED, leg_id=call.vendor_leg_id, conference_id=conference.id, muted=False
        )
        conference.ai_muted = False
        return
    if call.ai_leg_id:
        return
    target = settings.twilio_phone_number if telephony.name == "twilio" else call.vendor_phone
    if not target:
        conference.ai_enabled = False
        return
    try:
        placed = await telephony.place_call(
            target,
            url=leg_url(call.id, "AI_AGENT"),
            status_callback=webhook_url(call.id),
            ring_timeout=settings.voice_call_timeout,
            metadata={"call_id": str(call.id), "role": "AI_AGENT"},
        )
        await telephony.join_conference(
            placed.provider_call_id,
            conference.provider_conference_id,
            ConferenceJoinOptions(muted=True, start_on_enter=False, end_on_exit=False),
        )
    except TelephonyError as exc:
        logger.warning("voice_ai_leg_failed call_id=%s code=%s", call.id, exc.code)
        conference.ai_enabled = False
        conference.failure_reason = f"ai_leg: {exc.code}"
        return
    call.ai_leg_id = placed.provider_call_id
    await _set_participant(
        db,
        call.id,
        VoiceParticipantType.AI_AGENT,
        status=VoiceParticipantStatus.CONNECTED,
        leg_id=placed.provider_call_id,
        conference_id=conference.id,
        muted=True,
    )


async def end_conference(
    db: AsyncSession, *, org: Organization, user: User, conference: VoiceConference, reason: str | None = None
) -> VoiceConference:
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == conference.call_id))).scalar_one()
    if conference.status in {VoiceConferenceStatus.COMPLETED, VoiceConferenceStatus.CANCELLED, VoiceConferenceStatus.FAILED}:
        return conference
    telephony = provider()
    legs = [leg for leg in (call.vendor_leg_id, call.buyer_leg_id, call.ai_leg_id) if leg]
    try:
        await telephony.end_conference(conference.provider_conference_id, leg_ids=legs)
    except TelephonyError as exc:
        logger.warning("voice_end_conference_failed conference_id=%s code=%s", conference.id, exc.code)
    conference.status = VoiceConferenceStatus.COMPLETED
    conference.ended_at = utcnow()
    conference.end_reason = (reason or "ended_by_user")[:80]
    await finalize_call(db, call, status=VoiceCallStatus.COMPLETED, outcome="conference_ended")
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CONFERENCE_ENDED,
        entity_type="voice_conference",
        entity_id=conference.id,
        metadata={"reason": conference.end_reason},
    )
    await db.flush()
    return conference


async def set_ai_state(
    db: AsyncSession, *, conference: VoiceConference, enabled: bool | None = None, muted: bool | None = None
) -> VoiceConference:
    """Enable/disable or mute/unmute the AI on the bridge."""
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == conference.call_id))).scalar_one()
    telephony = provider()
    if enabled is not None:
        conference.ai_enabled = enabled
    if muted is not None:
        conference.ai_muted = muted
        if call.ai_leg_id and conference.status == VoiceConferenceStatus.ACTIVE:
            try:
                await telephony.set_mute(call.ai_leg_id, muted, conference_id=conference.provider_conference_id)
            except TelephonyError as exc:
                logger.warning("voice_ai_mute_failed conference_id=%s code=%s", conference.id, exc.code)
                raise service_unavailable(f"Could not change AI mute state: {exc.message}", code="PROVIDER_ERROR") from exc
    await _set_participant(db, call.id, VoiceParticipantType.AI_AGENT, muted=conference.ai_muted)
    await db.flush()
    return conference


async def speak_in_conference(db: AsyncSession, *, conference: VoiceConference, text: str) -> dict[str, Any]:
    """Have the AI say something on the bridge (dashboard announcement)."""
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == conference.call_id))).scalar_one()
    if conference.status != VoiceConferenceStatus.ACTIVE:
        raise conflict("The conference is not active", code="CONFERENCE_NOT_ACTIVE")
    if not conference.ai_enabled:
        raise conflict("The AI is disabled for this conference", code="AI_DISABLED")
    telephony = provider()
    if not call.ai_leg_id:
        raise conflict("The AI has no leg on this conference", code="AI_LEG_MISSING")
    try:
        await telephony.say(call.ai_leg_id, text[:1000], language=settings.voice_agent_language)
    except TelephonyError as exc:
        raise service_unavailable(f"Could not speak on the conference: {exc.message}", code="PROVIDER_ERROR") from exc
    await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=text[:1000], source="AI")
    await db.flush()
    return {"spoken": True, "ai_muted": conference.ai_muted}


# --------------------------------------------------------------------------- #
# Speech handling (provider turns and media-stream turns)
# --------------------------------------------------------------------------- #


async def handle_speech(
    db: AsyncSession,
    *,
    call: VoiceCall,
    role: str,
    text: str,
    confidence: float | None = None,
    source: str = "PROVIDER_STT",
) -> AgentTurn:
    """Process one utterance, persist it, and perform the resulting provider action."""
    text = (text or "").strip()
    bundle = await _bundle(db, call)
    ctx = build_context(bundle, call)
    speaker = VoiceParticipantType(role)
    if text:
        await add_transcript(
            db, call, speaker=speaker, text=text, language=detect_language(text), confidence=confidence, source=source
        )

    if role == "VENDOR":
        if call.status in {VoiceCallStatus.INITIATING, VoiceCallStatus.RINGING_VENDOR}:
            _transition(call, VoiceCallStatus.VENDOR_CONNECTED, reason="vendor_answered")
            await _set_participant(db, call.id, VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.CONNECTED)
        if call.status == VoiceCallStatus.VENDOR_CONNECTED:
            _transition(call, VoiceCallStatus.AI_NEGOTIATING, reason="vendor_spoke")
        if text and not await _has_consent(db, call.id, VoiceConsentType.AI_DISCLOSURE):
            await record_consent(
                db,
                call,
                consent_type=VoiceConsentType.AI_DISCLOSURE,
                status=VoiceConsentStatus.GRANTED,
                evidence_text=f"AI disclosure delivered; vendor continued: {text[:300]}",
                vendor_id=call.vendor_id,
            )
        if text and ctx.vendor_stage != VendorStage.HOLD:
            extraction = await extract_fields_ai(text)
            if extraction.fields:
                await upsert_quotation(
                    db,
                    call,
                    extraction,
                    vendor_id=call.vendor_id,
                    rfq_id=call.rfq_id,
                    negotiation_stage=ctx.vendor_stage == VendorStage.NEGOTIATION,
                )
                ctx.quotation = quotation_fields(await _latest_quotation(db, call.id))
        turn = await manager.handle_vendor(ctx, text)
        if turn.action == "START_RECORDING":
            await _start_recording(db, call, evidence=text)
        elif turn.action == "HOLD":
            call.conversation_state_json = ctx.state()
            if turn.say:
                await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
            await move_vendor_to_hold(db, call)
            return turn
        elif turn.action == "END":
            call.conversation_state_json = ctx.state()
            if turn.say:
                await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
            await finalize_call(
                db, call, status=VoiceCallStatus.CANCELLED, outcome="vendor_declined", failure_code="vendor_declined"
            )
            return turn
    elif role == "BUYER":
        if call.status == VoiceCallStatus.CALLING_BUYER:
            _transition(call, VoiceCallStatus.BUYER_CONNECTED, reason="buyer_answered")
            await _set_participant(db, call.id, VoiceParticipantType.BUYER, status=VoiceParticipantStatus.CONNECTED)
        if text and not await _has_consent(db, call.id, VoiceConsentType.AI_DISCLOSURE):
            await record_consent(
                db,
                call,
                consent_type=VoiceConsentType.AI_DISCLOSURE,
                status=VoiceConsentStatus.GRANTED,
                evidence_text=f"AI disclosure delivered to buyer; buyer continued: {text[:300]}",
                user_id=call.buyer_user_id,
            )
        turn = await manager.handle_buyer(ctx, text)
        if turn.action == "JOIN_CONFERENCE":
            call.conversation_state_json = ctx.state()
            if turn.say:
                await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
            await join_buyer_to_conference(db, call)
            return turn
        if turn.action == "RELEASE_VENDOR":
            call.conversation_state_json = ctx.state()
            if turn.say:
                await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
            await _buyer_decision_release(db, call, turn.reason or "buyer_declined")
            return turn
    else:
        turn = AgentTurn(say="", next_stage=ctx.vendor_stage, gather=False)

    call.conversation_state_json = ctx.state()
    if turn.say:
        await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
    await db.flush()
    return turn


async def _buyer_decision_release(db: AsyncSession, call: VoiceCall, reason: str) -> None:
    if reason == "buyer_declined":
        call.buyer_decision = VoiceBuyerDecision.DECLINED
        await record_consent(
            db,
            call,
            consent_type=VoiceConsentType.CONFERENCE_JOIN,
            status=VoiceConsentStatus.DECLINED,
            evidence_text="Buyer declined to join the conference",
            user_id=call.buyer_user_id,
        )
        await log_audit(
            db,
            org_id=call.org_id,
            user_id=call.buyer_user_id,
            action=AuditAction.VOICE_BUYER_DECLINED,
            entity_type="voice_call",
            entity_id=call.id,
        )
    else:
        call.buyer_decision = VoiceBuyerDecision.CALL_LATER
    call.buyer_decision_at = utcnow()
    await _release_vendor(db, call, reason=reason)
    status = VoiceCallStatus.COMPLETED if reason == "buyer_declined" else VoiceCallStatus.CALLBACK_REQUIRED
    _transition(call, status, reason=reason)
    call.outcome = reason
    await _summarize(db, call)
    if call.buyer_leg_id:
        try:
            await provider().hangup(call.buyer_leg_id)
        except TelephonyError:
            logger.warning("voice_buyer_hangup_failed call_id=%s", call.id)
    await db.flush()


async def _start_recording(db: AsyncSession, call: VoiceCall, *, evidence: str) -> None:
    """Start recording only after explicit consent and only when recording is enabled."""
    await record_consent(
        db,
        call,
        consent_type=VoiceConsentType.RECORDING,
        status=VoiceConsentStatus.GRANTED,
        evidence_text=f"Vendor consented on the call: {evidence[:300]}",
        vendor_id=call.vendor_id,
    )
    call.recording_consent = VoiceConsentStatus.GRANTED
    if not settings.voice_recording_enabled or not call.vendor_leg_id:
        return
    try:
        await provider().start_recording(call.vendor_leg_id, status_callback=webhook_url(call.id))
    except TelephonyError as exc:
        logger.warning("voice_recording_not_started call_id=%s code=%s", call.id, exc.code)
    await db.flush()


async def opening_turn(db: AsyncSession, call: VoiceCall, role: str) -> AgentTurn:
    """First AI line for a leg (used by the TwiML/ExoML instruction endpoints)."""
    bundle = await _bundle(db, call)
    ctx = build_context(bundle, call)
    turn = await manager.opening_vendor(ctx) if role == "VENDOR" else await manager.opening_buyer(ctx)
    # Persist the stage the opening leaves the call in (consent / decision), so the
    # speaker's very next words are handled as the answer to what was just asked.
    if role == "VENDOR":
        ctx.vendor_stage = turn.next_stage
    else:
        ctx.buyer_stage = turn.next_stage
    call.conversation_state_json = ctx.state()
    if turn.say:
        await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
    await db.flush()
    return turn


# --------------------------------------------------------------------------- #
# Provider events
# --------------------------------------------------------------------------- #


async def _find_call_by_leg(db: AsyncSession, leg_id: str | None) -> VoiceCall | None:
    if not leg_id:
        return None
    return (
        await db.execute(
            select(VoiceCall).where(
                or_(VoiceCall.vendor_leg_id == leg_id, VoiceCall.buyer_leg_id == leg_id, VoiceCall.ai_leg_id == leg_id)
            )
        )
    ).scalars().first()


def _role_for_leg(call: VoiceCall, leg_id: str | None) -> str | None:
    if leg_id and leg_id == call.vendor_leg_id:
        return "VENDOR"
    if leg_id and leg_id == call.buyer_leg_id:
        return "BUYER"
    if leg_id and leg_id == call.ai_leg_id:
        return "AI_AGENT"
    return None


async def handle_provider_event(db: AsyncSession, event: ProviderEvent) -> VoiceCall | None:
    """Apply a normalised provider event to the call state machine."""
    call = await _find_call_by_leg(db, event.leg_id)
    if call is None and event.call_id:
        call = (await db.execute(select(VoiceCall).where(VoiceCall.id == event.call_id))).scalar_one_or_none()
    if call is None:
        logger.info("voice_event_unmatched type=%s leg=%s", event.type, event.leg_id)
        return None
    role = event.role or _role_for_leg(call, event.leg_id)
    logger.info("voice_event call_id=%s type=%s role=%s status=%s", call.id, event.type, role, event.status)

    if event.type in {"call.initiated", "call.ringing"} and role == "VENDOR":
        if call.status == VoiceCallStatus.INITIATING:
            _transition(call, VoiceCallStatus.RINGING_VENDOR, reason=event.type)
    elif event.type == "call.answered":
        if role == "VENDOR" and call.status in {VoiceCallStatus.INITIATING, VoiceCallStatus.RINGING_VENDOR}:
            _transition(call, VoiceCallStatus.VENDOR_CONNECTED, reason="vendor_answered")
            await _set_participant(db, call.id, VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.CONNECTED)
        elif role == "BUYER" and call.status == VoiceCallStatus.CALLING_BUYER:
            _transition(call, VoiceCallStatus.BUYER_CONNECTED, reason="buyer_answered")
            await _set_participant(db, call.id, VoiceParticipantType.BUYER, status=VoiceParticipantStatus.CONNECTED)
    elif event.type in {"call.completed", "call.failed"}:
        await _handle_leg_end(db, call, role, reason=event.reason or event.status or event.type)
    elif event.type == "conference.ended":
        if call.status == VoiceCallStatus.CONFERENCE_ACTIVE:
            await finalize_call(db, call, status=VoiceCallStatus.COMPLETED, outcome="conference_ended")
    elif event.type == "recording.available":
        url = event.raw.get("recording_url") or event.raw.get("url")
        if url:
            call.recording_url = str(url)[:512]
    await db.flush()
    return call


async def _handle_leg_end(db: AsyncSession, call: VoiceCall, role: str | None, *, reason: str) -> None:
    reason = (reason or "ended").lower()
    if role == "AI_AGENT":
        await _set_participant(db, call.id, VoiceParticipantType.AI_AGENT, status=VoiceParticipantStatus.DISCONNECTED, disconnect_reason=reason)
        return
    if role == "VENDOR":
        await _set_participant(db, call.id, VoiceParticipantType.VENDOR, status=VoiceParticipantStatus.DISCONNECTED, disconnect_reason=reason)
        if call.status in {VoiceCallStatus.INITIATING, VoiceCallStatus.RINGING_VENDOR}:
            await _dial_failed(db, call, reason, f"Vendor leg ended before connecting: {reason}", retryable=reason in RETRYABLE_FAILURES)
        elif call.status == VoiceCallStatus.CONFERENCE_ACTIVE:
            await finalize_call(db, call, status=VoiceCallStatus.COMPLETED, outcome="conference_ended")
        elif call.status not in TERMINAL_STATUSES:
            call.failure_code = f"vendor_{reason}"
            await finalize_call(db, call, status=VoiceCallStatus.FAILED, outcome="vendor_disconnected", failure_code=call.failure_code)
        return
    if role == "BUYER":
        await _set_participant(db, call.id, VoiceParticipantType.BUYER, status=VoiceParticipantStatus.DISCONNECTED, disconnect_reason=reason)
        if call.status == VoiceCallStatus.CALLING_BUYER:
            await _buyer_unavailable(db, call, f"buyer_{reason}")
        elif call.status == VoiceCallStatus.BUYER_CONNECTED:
            await _buyer_decision_release(db, call, "buyer_disconnected")
        elif call.status == VoiceCallStatus.CONFERENCE_ACTIVE:
            await finalize_call(db, call, status=VoiceCallStatus.COMPLETED, outcome="conference_ended")
        return
    logger.info("voice_leg_end_unhandled call_id=%s role=%s reason=%s", call.id, role, reason)


# --------------------------------------------------------------------------- #
# Completion
# --------------------------------------------------------------------------- #


async def build_procurement_summary(db: AsyncSession, call: VoiceCall) -> dict[str, Any]:
    bundle = await _bundle(db, call)
    rfq: Rfq = bundle["rfq"]
    vendor: Vendor = bundle["vendor"]
    quotation: VendorQuotation | None = bundle["quotation"]
    conference = await _conference_for_call(db, call.id)
    events = (
        await db.execute(select(VoiceNegotiationEvent).where(VoiceNegotiationEvent.call_id == call.id).order_by(VoiceNegotiationEvent.created_at))
    ).scalars().all()
    utterances = int(
        (
            await db.execute(select(func.count()).select_from(VoiceTranscript).where(VoiceTranscript.call_id == call.id))
        ).scalar_one()
    )
    fields = quotation_fields(quotation)
    return {
        "rfq": {
            "id": str(rfq.id),
            "rfq_code": rfq.rfq_code,
            "item_name": rfq.item_name,
            "quantity": _dec(rfq.quantity),
            "unit": rfq.unit,
        },
        "vendor": {"id": str(vendor.id), "company_name": vendor.company_name},
        "quotation": (
            {
                **{name: _field_out(name, fields[name]) for name in QUOTATION_FIELDS},
                "known_total": _money_str(fields.get("known_total")),
                "not_provided": list(quotation.not_provided_json or []),
                "verified": dict(quotation.verified_json or {}),
                "status": _ev(quotation.status),
                "source": quotation.source,
            }
            if quotation
            else None
        ),
        "negotiation": {
            "events": [
                {
                    "type": event.event_type.value,
                    "field": event.field_name,
                    "previous": event.previous_value,
                    "new": event.new_value,
                    "proposed_by": event.proposed_by.value,
                    "accepted": event.accepted,
                    "at": _iso(event.created_at),
                }
                for event in events
            ],
            "rounds": int((call.conversation_state_json or {}).get("negotiation_rounds") or 0),
        },
        "buyer": {
            "decision": call.buyer_decision.value,
            "decision_at": _iso(call.buyer_decision_at),
            "approved_conference_join": call.buyer_decision == VoiceBuyerDecision.APPROVED,
        },
        "conference": (
            {
                "status": _ev(conference.status),
                "started_at": _iso(conference.buyer_joined_at),
                "ended_at": _iso(conference.ended_at),
                "ai_enabled": conference.ai_enabled,
            }
            if conference
            else None
        ),
        "transcript": {"utterances": utterances},
        "call": {
            "status": _ev(call.status),
            "outcome": call.outcome,
            "duration_seconds": call.duration_seconds,
            "is_simulated": call.is_simulated,
        },
        "purchase_order": {
            "created": False,
            "note": "A voice call never creates a purchase order. A PO requires the existing approval workflow.",
        },
        "generated_at": utcnow().isoformat(),
    }


async def _sync_quote(db: AsyncSession, call: VoiceCall, quotation: VendorQuotation) -> None:
    """Mirror a complete voice quotation into `quotes` (never for simulated calls)."""
    if call.is_simulated or quotation.quote_id is not None:
        return
    required = (
        quotation.unit_price,
        quotation.quantity,
        quotation.gst_percent,
        quotation.freight_cost,
        quotation.delivery_days,
        quotation.credit_days,
    )
    if any(value is None for value in required):
        return  # incomplete: never default a missing cost or term
    total = compute_landed_cost(
        unit_price=quotation.unit_price,
        quantity=quotation.quantity,
        freight_cost=quotation.freight_cost,
        gst_percent=quotation.gst_percent,
    )
    quote = Quote(
        org_id=call.org_id,
        rfq_id=call.rfq_id,
        vendor_id=call.vendor_id,
        unit_price=quotation.unit_price,
        gst_percent=quotation.gst_percent,
        freight_cost=quotation.freight_cost,
        quantity=quotation.quantity,
        total_landed_cost=total,
        credit_days=quotation.credit_days,
        delivery_days=quotation.delivery_days,
        validity_date=quotation.validity_date,
        ai_score=Decimal("0.00"),
        confidence_score=quotation.extraction_confidence,
        anomalies_json=[{"code": "VOICE_CAPTURED", "message": "Captured on a voice call; verify before ordering."}],
        raw_text=(quotation.raw_transcript_excerpt or "")[:8000] or None,
        status=QuoteStatus.RECEIVED,
        source_channel=DispatchChannel.VOICE,
    )
    db.add(quote)
    await db.flush()
    quotation.quote_id = quote.id


async def finalize_call(
    db: AsyncSession,
    call: VoiceCall,
    *,
    status: VoiceCallStatus,
    outcome: str,
    failure_code: str | None = None,
) -> None:
    """Close a call: end the bridge, summarise, and move to a terminal status."""
    if call.status in TERMINAL_STATUSES:
        return
    telephony = provider()
    conference = await _conference_for_call(db, call.id)
    legs = [leg for leg in (call.vendor_leg_id, call.buyer_leg_id, call.ai_leg_id) if leg]
    if conference and conference.status not in {VoiceConferenceStatus.COMPLETED, VoiceConferenceStatus.CANCELLED, VoiceConferenceStatus.FAILED}:
        try:
            await telephony.end_conference(conference.provider_conference_id, leg_ids=legs)
        except TelephonyError as exc:
            logger.warning("voice_finalize_conference_failed call_id=%s code=%s", call.id, exc.code)
        conference.status = VoiceConferenceStatus.CANCELLED if status == VoiceCallStatus.CANCELLED else VoiceConferenceStatus.COMPLETED
        conference.ended_at = utcnow()
        conference.end_reason = outcome[:80]
    for leg in legs:
        try:
            await telephony.hangup(leg)
        except TelephonyError:
            logger.info("voice_finalize_hangup_skipped call_id=%s leg=%s", call.id, leg)

    quotation = await _latest_quotation(db, call.id)
    if quotation is not None:
        events = int(
            (
                await db.execute(
                    select(func.count()).select_from(VoiceNegotiationEvent).where(VoiceNegotiationEvent.call_id == call.id)
                )
            ).scalar_one()
        )
        if events:
            quotation.status = VoiceQuotationStatus.NEGOTIATED
        await _sync_quote(db, call, quotation)
    if failure_code:
        call.failure_code = failure_code
    call.outcome = outcome
    _transition(call, status, reason=outcome)
    await _summarize(db, call)
    for participant_type in (VoiceParticipantType.VENDOR, VoiceParticipantType.BUYER, VoiceParticipantType.AI_AGENT):
        await _set_participant(db, call.id, participant_type, status=VoiceParticipantStatus.DISCONNECTED, disconnect_reason=outcome)
    await log_audit(
        db,
        org_id=call.org_id,
        user_id=call.buyer_user_id,
        action=AuditAction.VOICE_CALL_COMPLETED if status == VoiceCallStatus.COMPLETED else AuditAction.VOICE_CALL_FAILED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"status": status.value, "outcome": outcome, "failure_code": call.failure_code},
    )
    await _refresh_campaign_status(db, call.campaign_id)
    await db.flush()


async def _summarize(db: AsyncSession, call: VoiceCall) -> None:
    """Fill the procurement summary, negotiation outcome and transcript summary."""
    quotation = await _latest_quotation(db, call.id)
    summary = await build_procurement_summary(db, call)
    call.procurement_summary_json = summary
    campaign = (await db.execute(select(VoiceCampaign).where(VoiceCampaign.id == call.campaign_id))).scalar_one()
    call.negotiation_outcome_json = {
        "rounds": int((call.conversation_state_json or {}).get("negotiation_rounds") or 0),
        "final_unit_price": _money_str(quotation.unit_price) if quotation else None,
        "target_unit_price": _money_str(campaign.target_unit_price),
        "events": summary["negotiation"]["events"],
    }
    transcript = (
        await db.execute(select(VoiceTranscript).where(VoiceTranscript.call_id == call.id).order_by(VoiceTranscript.sequence))
    ).scalars().all()
    call.transcript_summary = " ".join(f"{row.speaker.value}: {row.text}" for row in transcript)[:4000] or None


async def _refresh_campaign_status(db: AsyncSession, campaign_id: uuid.UUID) -> None:
    campaign = (await db.execute(select(VoiceCampaign).where(VoiceCampaign.id == campaign_id))).scalar_one_or_none()
    if campaign is None or campaign.status != VoiceCampaignStatus.RUNNING:
        return
    statuses = list(
        (await db.execute(select(VoiceCall.status).where(VoiceCall.campaign_id == campaign_id))).scalars().all()
    )
    if not statuses or any(status not in TERMINAL_STATUSES for status in statuses):
        return
    campaign.status = VoiceCampaignStatus.COMPLETED
    campaign.completed_at = utcnow()
    campaign.summary_json = {
        "calls": len(statuses),
        "completed": sum(1 for status in statuses if status == VoiceCallStatus.COMPLETED),
        "callbacks_required": sum(1 for status in statuses if status == VoiceCallStatus.CALLBACK_REQUIRED),
        "failed": sum(1 for status in statuses if status == VoiceCallStatus.FAILED),
        "cancelled": sum(1 for status in statuses if status == VoiceCallStatus.CANCELLED),
        "purchase_orders_created": 0,
    }


# --------------------------------------------------------------------------- #
# Dashboard actions
# --------------------------------------------------------------------------- #


async def buyer_decision(
    db: AsyncSession,
    *,
    org: Organization,
    user: User,
    call: VoiceCall,
    decision: str,
    notes: str | None = None,
    ip_address: str | None = None,
) -> VoiceCall:
    """Dashboard path: approve (dial the buyer now), decline, or request a callback."""
    decision = decision.upper()
    if decision not in {"APPROVED", "DECLINED", "CALL_LATER"}:
        raise unprocessable("Decision must be APPROVED, DECLINED or CALL_LATER", code="INVALID_DECISION")
    if call.status not in {VoiceCallStatus.WAITING_FOR_BUYER, VoiceCallStatus.CALLING_BUYER}:
        raise conflict(
            f"The buyer decision applies while the vendor is on hold (call is {call.status.value})",
            code="DECISION_NOT_APPLICABLE",
        )
    call.buyer_decision_notes = (notes or "")[:1000] or None
    call.buyer_decision_by = user.id
    if decision == "APPROVED":
        call.buyer_decision = VoiceBuyerDecision.APPROVED
        call.buyer_decision_at = utcnow()
        await log_audit(
            db,
            org_id=org.id,
            user_id=user.id,
            action=AuditAction.VOICE_BUYER_APPROVED,
            entity_type="voice_call",
            entity_id=call.id,
            metadata={"source": "dashboard"},
            ip_address=ip_address,
        )
        if call.status == VoiceCallStatus.WAITING_FOR_BUYER:
            await voice_jobs.enqueue_job(
                db, org_id=org.id, job_type=VoiceJobType.PLACE_BUYER_CALL, call_id=call.id, campaign_id=call.campaign_id
            )
    else:
        reason = "buyer_declined" if decision == "DECLINED" else "buyer_call_later"
        await _release_vendor(db, call, reason=reason)
        call.buyer_decision = VoiceBuyerDecision.DECLINED if decision == "DECLINED" else VoiceBuyerDecision.CALL_LATER
        call.buyer_decision_at = utcnow()
        _transition(
            call,
            VoiceCallStatus.COMPLETED if decision == "DECLINED" else VoiceCallStatus.CALLBACK_REQUIRED,
            reason=reason,
        )
        call.outcome = reason
        await _summarize(db, call)
        await _refresh_campaign_status(db, call.campaign_id)
        await log_audit(
            db,
            org_id=org.id,
            user_id=user.id,
            action=AuditAction.VOICE_BUYER_DECLINED,
            entity_type="voice_call",
            entity_id=call.id,
            metadata={"source": "dashboard", "decision": decision},
            ip_address=ip_address,
        )
    await db.flush()
    return call


async def retry_call(db: AsyncSession, *, org: Organization, user: User, call: VoiceCall) -> VoiceCall:
    """Retry a failed or callback-required call (bounded by `max_attempts`)."""
    if call.status not in {VoiceCallStatus.FAILED, VoiceCallStatus.CALLBACK_REQUIRED}:
        raise conflict("Only a failed or callback-required call can be retried", code="CALL_NOT_RETRYABLE")
    if call.attempt_number >= call.max_attempts:
        raise conflict(
            f"This vendor has already been called {call.attempt_number} time(s) for this RFQ",
            code="MAX_ATTEMPTS_REACHED",
        )
    if not calling_window_open():
        raise conflict("Calls are only placed inside the calling window", code="OUTSIDE_CALLING_WINDOW")
    call.attempt_number += 1
    call.vendor_leg_id = None
    call.buyer_leg_id = None
    call.ai_leg_id = None
    call.failure_code = None
    call.failure_reason = None
    call.next_retry_at = None
    call.conversation_state_json = {}
    logger.info("voice_manual_retry call_id=%s attempt=%s", call.id, call.attempt_number)
    call.status = VoiceCallStatus.PENDING
    await voice_jobs.enqueue_job(
        db, org_id=org.id, job_type=VoiceJobType.START_VENDOR_CALL, call_id=call.id, campaign_id=call.campaign_id
    )
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CALL_STARTED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"attempt": call.attempt_number, "source": "manual_retry"},
    )
    await db.flush()
    return call


async def pause_call(db: AsyncSession, *, org: Organization, user: User, call: VoiceCall) -> VoiceCall:
    """Hold the vendor now and defer the buyer call until the buyer resumes."""
    if call.status in {VoiceCallStatus.VENDOR_CONNECTED, VoiceCallStatus.AI_NEGOTIATING}:
        await move_vendor_to_hold(db, call)
    if call.status != VoiceCallStatus.WAITING_FOR_BUYER:
        raise conflict(
            f"A call can only be paused while the vendor is negotiating or on hold (call is {call.status.value})",
            code="CALL_NOT_PAUSABLE",
        )
    jobs = (
        await db.execute(
            select(VoiceJob).where(
                VoiceJob.call_id == call.id,
                VoiceJob.job_type == VoiceJobType.PLACE_BUYER_CALL,
                VoiceJob.status == VoiceJobStatus.PENDING,
            )
        )
    ).scalars().all()
    for job in jobs:
        job.status = VoiceJobStatus.CANCELLED
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CAMPAIGN_PAUSED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"buyer_call_deferred": True},
    )
    await db.flush()
    return call


async def resume_call(db: AsyncSession, *, org: Organization, user: User, call: VoiceCall) -> VoiceCall:
    """Resume a paused call: dial the buyer while the vendor is still on hold."""
    if call.status != VoiceCallStatus.WAITING_FOR_BUYER:
        raise conflict("Only a call waiting for the buyer can be resumed", code="CALL_NOT_RESUMABLE")
    await voice_jobs.enqueue_job(
        db, org_id=org.id, job_type=VoiceJobType.PLACE_BUYER_CALL, call_id=call.id, campaign_id=call.campaign_id
    )
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_CAMPAIGN_RESUMED,
        entity_type="voice_call",
        entity_id=call.id,
    )
    await db.flush()
    return call


async def record_manual_negotiation(
    db: AsyncSession,
    *,
    org: Organization,
    user: User,
    call: VoiceCall,
    payload: dict[str, Any],
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Record a negotiated change agreed during the conference (dashboard entry)."""
    if call.status in TERMINAL_STATUSES:
        raise conflict("The call has ended; its negotiation record is final", code="CALL_ENDED")
    quotation = await _latest_quotation(db, call.id)
    field_name = str(payload["field_name"])
    new_value = payload.get("new_value")
    accepted = payload.get("accepted")
    if accepted and new_value is not None and field_name in QUOTATION_FIELDS:
        extraction = ExtractionResult(
            fields={field_name: new_value},
            evidence={field_name: payload.get("notes") or "Recorded from the dashboard during the call"},
            confidence={field_name: 0.9},
        )
        quotation = await upsert_quotation(
            db,
            call,
            extraction,
            vendor_id=call.vendor_id,
            rfq_id=call.rfq_id,
            negotiation_stage=False,
        )
    event = await record_negotiation_event(
        db,
        call,
        quotation,
        event_type=VoiceNegotiationEventType(payload["event_type"]),
        field_name=field_name,
        previous_value=payload.get("previous_value"),
        new_value=new_value,
        proposed_by=VoiceParticipantType(payload.get("proposed_by", "BUYER")),
        accepted=accepted,
        notes=payload.get("notes"),
    )
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_QUOTATION_UPDATED,
        entity_type="voice_call",
        entity_id=call.id,
        metadata={"event": event.event_type.value, "field": field_name},
        ip_address=ip_address,
    )
    await db.flush()
    return {
        "id": str(event.id),
        "event_type": event.event_type.value,
        "field_name": event.field_name,
        "previous_value": event.previous_value,
        "new_value": event.new_value,
        "proposed_by": event.proposed_by.value,
        "accepted": event.accepted,
        "quotation": quotation_out(quotation) if quotation else None,
    }


async def hold_timeout(db: AsyncSession, call: VoiceCall) -> None:
    """The vendor waited longer than the hold timeout: release them and request a callback."""
    if call.status not in {VoiceCallStatus.WAITING_FOR_BUYER, VoiceCallStatus.CALLING_BUYER}:
        return
    logger.info("voice_hold_timeout call_id=%s", call.id)
    await _release_vendor(db, call, reason="hold_timeout")
    if call.buyer_leg_id:
        try:
            await provider().hangup(call.buyer_leg_id)
        except TelephonyError:
            logger.warning("voice_hold_timeout_buyer_hangup_failed call_id=%s", call.id)
    call.failure_code = "hold_timeout"
    _transition(call, VoiceCallStatus.CALLBACK_REQUIRED, reason="hold_timeout")
    call.outcome = "callback_required"
    await _summarize(db, call)
    await _refresh_campaign_status(db, call.campaign_id)
    await db.flush()


# --------------------------------------------------------------------------- #
# Quotations, comparison, summary
# --------------------------------------------------------------------------- #


async def list_quotations(db: AsyncSession, *, org_id: uuid.UUID, rfq_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(VendorQuotation)
            .where(VendorQuotation.org_id == org_id, VendorQuotation.rfq_id == rfq_id, VendorQuotation.is_latest.is_(True))
            .order_by(VendorQuotation.created_at)
        )
    ).scalars().all()
    return [quotation_out(row) for row in rows]


async def verify_quotation_fields(
    db: AsyncSession,
    *,
    org: Organization,
    user: User,
    quotation_id: uuid.UUID,
    fields: dict[str, str],
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Mark quotation fields as verified with evidence (claim → verified)."""
    quotation = (
        await db.execute(
            select(VendorQuotation).where(VendorQuotation.id == quotation_id, VendorQuotation.org_id == org.id)
        )
    ).scalar_one_or_none()
    if quotation is None:
        raise not_found("Vendor quotation", code="QUOTATION_NOT_FOUND")
    verified = dict(quotation.verified_json or {})
    for name, evidence in fields.items():
        if name not in QUOTATION_FIELDS:
            raise unprocessable(f"Unknown quotation field: {name}", code="UNKNOWN_FIELD")
        if getattr(quotation, name, None) is None:
            raise unprocessable(f"{name} was not provided by the vendor and cannot be verified", code="FIELD_NOT_PROVIDED")
        verified[name] = evidence[:300]
    quotation.verified_json = verified
    quotation.status = VoiceQuotationStatus.VERIFIED if len(verified) >= len(REPORTED_FIELDS) else quotation.status
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_QUOTATION_UPDATED,
        entity_type="vendor_quotation",
        entity_id=quotation.id,
        metadata={"verified_fields": sorted(verified)},
        ip_address=ip_address,
    )
    await db.flush()
    return quotation_out(quotation)


async def rfq_comparison(
    db: AsyncSession, *, org_id: uuid.UUID, rfq_id: uuid.UUID, weights: dict[str, Any] | None = None
) -> dict[str, Any]:
    rfq = await load_rfq_for_org(db, org_id=org_id, rfq_id=rfq_id)
    rows = (
        await db.execute(
            select(VendorQuotation, Vendor, VoiceCall)
            .join(Vendor, Vendor.id == VendorQuotation.vendor_id)
            .outerjoin(VoiceCall, VoiceCall.id == VendorQuotation.call_id)
            .where(
                VendorQuotation.org_id == org_id,
                VendorQuotation.rfq_id == rfq_id,
                VendorQuotation.is_latest.is_(True),
            )
        )
    ).all()
    quotations: list[dict[str, Any]] = []
    for quotation, vendor, call in rows:
        fields = quotation_fields(quotation)
        quotations.append(
            {
                "vendor_id": str(vendor.id),
                "vendor_name": vendor.company_name,
                "call_id": str(call.id) if call else None,
                "quotation_id": str(quotation.id),
                "is_simulated": bool(call.is_simulated) if call else quotation.source == "SIMULATED",
                "unit_price": fields.get("unit_price"),
                "known_total": fields.get("known_total"),
                "delivery_days": fields.get("delivery_days"),
                "warranty_months": fields.get("warranty_months"),
            }
        )
    result = compare(quotations, weights)
    result["rfq_id"] = str(rfq.id)
    result["rfq_code"] = rfq.rfq_code
    result["includes_simulated"] = any(item["is_simulated"] for item in quotations)
    return result


async def rfq_summary(db: AsyncSession, *, org_id: uuid.UUID, rfq_id: uuid.UUID) -> dict[str, Any]:
    rfq = await load_rfq_for_org(db, org_id=org_id, rfq_id=rfq_id)
    calls = (
        await db.execute(select(VoiceCall).where(VoiceCall.org_id == org_id, VoiceCall.rfq_id == rfq_id).order_by(VoiceCall.created_at))
    ).scalars().all()
    return {
        "rfq": {
            "id": str(rfq.id),
            "rfq_code": rfq.rfq_code,
            "title": rfq.title,
            "item_name": rfq.item_name,
            "quantity": _dec(rfq.quantity),
            "unit": rfq.unit,
            "status": _ev(rfq.status),
        },
        "requirements": dict(rfq.requirements_json or {}),
        "target_unit_price": _money_str(rfq.target_unit_price),
        "calls": [await build_procurement_summary(db, call) for call in calls],
        "quotations": await list_quotations(db, org_id=org_id, rfq_id=rfq_id),
        "purchase_orders_created": 0,
    }


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #


async def dashboard(db: AsyncSession, *, org_id: uuid.UUID) -> dict[str, Any]:
    """KPI cards and status breakdown computed from real rows only."""
    status_rows = (
        await db.execute(select(VoiceCall.status, func.count()).where(VoiceCall.org_id == org_id).group_by(VoiceCall.status))
    ).all()
    counts = {status.value: 0 for status in VoiceCallStatus}
    for status, count in status_rows:
        counts[status.value] = int(count)
    campaigns = int(
        (await db.execute(select(func.count()).select_from(VoiceCampaign).where(VoiceCampaign.org_id == org_id))).scalar_one()
    )
    vendors_contacted = int(
        (
            await db.execute(
                select(func.count(func.distinct(VoiceCall.vendor_id))).where(VoiceCall.org_id == org_id)
            )
        ).scalar_one()
    )
    quotations = int(
        (
            await db.execute(
                select(func.count())
                .select_from(VendorQuotation)
                .where(VendorQuotation.org_id == org_id, VendorQuotation.is_latest.is_(True))
            )
        ).scalar_one()
    )
    approvals = int(
        (
            await db.execute(
                select(func.count())
                .select_from(VoiceCall)
                .where(VoiceCall.org_id == org_id, VoiceCall.buyer_decision == VoiceBuyerDecision.APPROVED)
            )
        ).scalar_one()
    )
    active = sum(counts[status.value] for status in ACTIVE_STATUSES)
    kpis = [
        {"key": "campaigns", "label": "Campaigns", "value": campaigns},
        {"key": "active_calls", "label": "Active calls", "value": active},
        {"key": "completed_calls", "label": "Completed calls", "value": counts[VoiceCallStatus.COMPLETED.value]},
        {"key": "vendors_contacted", "label": "Vendors contacted", "value": vendors_contacted},
        {"key": "quotations", "label": "Quotations captured", "value": quotations},
        {"key": "buyer_approvals", "label": "Buyer approvals", "value": approvals},
        {"key": "callbacks_required", "label": "Callbacks required", "value": counts[VoiceCallStatus.CALLBACK_REQUIRED.value]},
    ]
    recent = (
        await db.execute(select(VoiceCall).where(VoiceCall.org_id == org_id).order_by(VoiceCall.created_at.desc()).limit(10))
    ).scalars().all()
    return {
        "kpis": kpis,
        "status_counts": counts,
        "recent_calls": [await call_out(db, call) for call in recent],
        "config": voice_config(),
        "generated_at": utcnow().isoformat(),
    }


# --------------------------------------------------------------------------- #
# Buyer phone verification
# --------------------------------------------------------------------------- #

VERIFICATION_TTL_MINUTES = 10
MAX_VERIFICATION_ATTEMPTS = 5


async def request_phone_verification(
    db: AsyncSession, *, org: Organization, user: User, phone: str
) -> dict[str, Any]:
    """Send a one-time code to prove the buyer controls the callback number."""
    normalised = normalise_e164(phone)
    if not normalised:
        raise unprocessable("Phone number must be a valid E.164 number", fields={"phone": "invalid"}, code="INVALID_PHONE")
    now = utcnow()
    recent = int(
        (
            await db.execute(
                select(func.count())
                .select_from(VoicePhoneVerification)
                .where(
                    VoicePhoneVerification.user_id == user.id,
                    VoicePhoneVerification.created_at >= now - timedelta(minutes=15),
                )
            )
        ).scalar_one()
    )
    if recent >= 3:
        raise _rate_limited("Too many verification codes requested; try again in a few minutes")
    code = generate_code(6)
    record = VoicePhoneVerification(
        org_id=org.id,
        user_id=user.id,
        phone=normalised,
        phone_masked=mask_phone(normalised),
        code_hash=hash_code(code),
        expires_at=now + timedelta(minutes=VERIFICATION_TTL_MINUTES),
        attempts=0,
    )
    db.add(record)
    await db.flush()
    delivery = await _deliver_code(user, normalised, code)
    result = {
        "phone_masked": record.phone_masked,
        "expires_in_seconds": VERIFICATION_TTL_MINUTES * 60,
        "delivery": delivery,
    }
    if settings.voice_is_mock and not settings.is_production:
        # Local/mock mode only: surfaces the code so the flow can be exercised without SMS/email.
        result["debug_code"] = code
    return result


async def _deliver_code(user: User, phone: str, code: str) -> str:
    from app.integrations.email_client import send_email
    from app.integrations.whatsapp_client import send_whatsapp

    message = f"Your Vendora verification code is {code}. It expires in {VERIFICATION_TTL_MINUTES} minutes."
    if settings.whatsapp_token and settings.whatsapp_phone_number_id and not settings.mock_external:
        result = await send_whatsapp(to=phone, body_text=message)
        if result.ok:
            return "whatsapp"
    if not settings.mock_external:
        result = await send_email(
            to=user.email, subject="Vendora phone verification", body_text=message
        )
        if result.ok:
            return "email"
    logger.info("voice_verification_code_mock user_id=%s phone=%s", user.id, mask_phone(phone))
    return "mock"


async def verify_phone(db: AsyncSession, *, org: Organization, user: User, code: str) -> dict[str, Any]:
    now = utcnow()
    record = (
        await db.execute(
            select(VoicePhoneVerification)
            .where(
                VoicePhoneVerification.user_id == user.id,
                VoicePhoneVerification.verified_at.is_(None),
                VoicePhoneVerification.expires_at > now,
            )
            .order_by(VoicePhoneVerification.created_at.desc())
        )
    ).scalars().first()
    if record is None:
        raise bad_request("No active verification code; request a new one", code="VERIFICATION_EXPIRED")
    record.attempts += 1
    if record.attempts > MAX_VERIFICATION_ATTEMPTS:
        raise _rate_limited("Too many incorrect verification attempts")
    if not verify_code(code, record.code_hash):
        await db.flush()
        raise bad_request("Incorrect verification code", code="VERIFICATION_FAILED")
    record.verified_at = now
    user.phone = record.phone
    user.phone_masked = record.phone_masked
    user.phone_verified_at = now
    campaigns = (
        await db.execute(
            select(VoiceCampaign).where(
                VoiceCampaign.org_id == org.id,
                VoiceCampaign.buyer_user_id == user.id,
                VoiceCampaign.status == VoiceCampaignStatus.DRAFT,
            )
        )
    ).scalars().all()
    for campaign in campaigns:
        campaign.buyer_phone = record.phone
        campaign.buyer_phone_masked = record.phone_masked
        campaign.buyer_phone_verified = True
        campaign.status = VoiceCampaignStatus.READY
    await log_audit(
        db,
        org_id=org.id,
        user_id=user.id,
        action=AuditAction.VOICE_PHONE_VERIFIED,
        entity_type="user",
        entity_id=user.id,
        metadata={"phone_masked": record.phone_masked},
    )
    await db.flush()
    return {"verified": True, "phone_masked": record.phone_masked, "campaigns_ready": len(campaigns)}


# --------------------------------------------------------------------------- #
# Retention
# --------------------------------------------------------------------------- #


async def purge_expired(db: AsyncSession, *, org_id: uuid.UUID | None = None) -> dict[str, int]:
    """Delete transcripts, recordings references and expired codes past the retention window."""
    cutoff = utcnow() - timedelta(days=settings.voice_data_retention_days)
    call_stmt = select(VoiceCall.id).where(VoiceCall.ended_at.is_not(None), VoiceCall.ended_at < cutoff)
    if org_id:
        call_stmt = call_stmt.where(VoiceCall.org_id == org_id)
    call_ids = list((await db.execute(call_stmt)).scalars().all())
    transcripts = 0
    if call_ids:
        rows = (await db.execute(select(VoiceTranscript).where(VoiceTranscript.call_id.in_(call_ids)))).scalars().all()
        for row in rows:
            await db.delete(row)
            transcripts += 1
        calls = (await db.execute(select(VoiceCall).where(VoiceCall.id.in_(call_ids)))).scalars().all()
        for call in calls:
            call.transcript_summary = None
            call.recording_url = None
            call.procurement_summary_json = {}
    codes = (
        await db.execute(select(VoicePhoneVerification).where(VoicePhoneVerification.expires_at < utcnow()))
    ).scalars().all()
    for record in codes:
        await db.delete(record)
    if org_id is not None:
        await log_audit(
            db,
            org_id=org_id,
            user_id=None,
            action=AuditAction.VOICE_DATA_PURGED,
            entity_type="voice_call",
            metadata={"calls": len(call_ids), "transcripts": transcripts, "codes": len(codes)},
        )
    await db.flush()
    return {"calls": len(call_ids), "transcripts": transcripts, "verification_codes": len(codes)}


# --------------------------------------------------------------------------- #
# Job handlers
# --------------------------------------------------------------------------- #


async def _job_start_vendor_call(db: AsyncSession, job: VoiceJob) -> None:
    if not job.call_id:
        return
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == job.call_id))).scalar_one_or_none()
    if call is not None:
        await start_vendor_call(db, call)


async def _job_place_buyer_call(db: AsyncSession, job: VoiceJob) -> None:
    if not job.call_id:
        return
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == job.call_id))).scalar_one_or_none()
    if call is not None:
        await place_buyer_call(db, call)


async def _job_hold_timeout(db: AsyncSession, job: VoiceJob) -> None:
    if not job.call_id:
        return
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == job.call_id))).scalar_one_or_none()
    if call is not None:
        await hold_timeout(db, call)


async def _job_retry_call(db: AsyncSession, job: VoiceJob) -> None:
    if not job.call_id:
        return
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == job.call_id))).scalar_one_or_none()
    if call is None or call.status not in {VoiceCallStatus.FAILED, VoiceCallStatus.CALLBACK_REQUIRED}:
        return
    if call.attempt_number >= call.max_attempts or not calling_window_open():
        return
    call.attempt_number += 1
    call.vendor_leg_id = None
    call.buyer_leg_id = None
    call.ai_leg_id = None
    call.next_retry_at = None
    call.status = VoiceCallStatus.PENDING
    await start_vendor_call(db, call)


async def _job_finalize_call(db: AsyncSession, job: VoiceJob) -> None:
    if not job.call_id:
        return
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == job.call_id))).scalar_one_or_none()
    if call is not None and call.status not in TERMINAL_STATUSES:
        await finalize_call(db, call, status=VoiceCallStatus.FAILED, outcome=str(job.payload_json.get("outcome", "finalized")))


async def _job_poll_provider(db: AsyncSession, job: VoiceJob) -> None:
    """Fetch pending events for legs of providers without push webhooks (Exotel)."""
    telephony = provider()
    call = None
    if job.call_id:
        call = (await db.execute(select(VoiceCall).where(VoiceCall.id == job.call_id))).scalar_one_or_none()
    legs = [leg for leg in ((call.vendor_leg_id, call.buyer_leg_id) if call else ()) if leg]
    for leg in legs:
        for event in await telephony.poll_events(leg):
            await handle_provider_event(db, event)
    if call is not None and call.status not in TERMINAL_STATUSES:
        await voice_jobs.enqueue_job(
            db,
            org_id=call.org_id,
            job_type=VoiceJobType.POLL_PROVIDER,
            call_id=call.id,
            campaign_id=call.campaign_id,
            run_at=utcnow() + timedelta(seconds=10),
            max_attempts=1,
        )


async def _job_transcribe_recording(db: AsyncSession, job: VoiceJob) -> None:  # pragma: no cover - provider dependent
    logger.info("voice_transcribe_recording_skipped job_id=%s reason=not_configured", job.id)


#: The simulator never invents a price: without an explicit script the vendor declines to quote.
DEFAULT_VENDOR_SCRIPT: tuple[str, ...] = (
    "Yes, this is the vendor. You may record the call.",
    "Yes, we can supply this item. I will not share a price on this call.",
    "That is all I can say.",
)


async def simulate_call(
    db: AsyncSession,
    call: VoiceCall,
    *,
    vendor_script: list[str] | None = None,
    buyer_reply: str | None = None,
) -> VoiceCall:
    """Drive a full mock call (mock provider only). Results are flagged `is_simulated`."""
    telephony = provider()
    if telephony.name != "mock":
        raise service_unavailable("Simulation is only available with the mock provider", code="SIMULATION_UNAVAILABLE")
    if call.status not in {VoiceCallStatus.PENDING, VoiceCallStatus.INITIATING, VoiceCallStatus.RINGING_VENDOR}:
        raise conflict(
            "Only a call that has not been answered yet can be simulated", code="CALL_NOT_SIMULATABLE"
        )
    call.is_simulated = True
    if call.status in {VoiceCallStatus.PENDING, VoiceCallStatus.INITIATING}:
        await start_vendor_call(db, call)
    if call.status == VoiceCallStatus.RINGING_VENDOR and call.vendor_leg_id:
        await handle_provider_event(
            db, ProviderEvent(type="call.answered", call_id=call.id, role="VENDOR", leg_id=call.vendor_leg_id)
        )
    await opening_turn(db, call, "VENDOR")  # AI disclosure + recording-consent question
    for utterance in vendor_script or list(DEFAULT_VENDOR_SCRIPT):
        if call.status in TERMINAL_STATUSES or call.status == VoiceCallStatus.WAITING_FOR_BUYER:
            break
        await handle_speech(db, call=call, role="VENDOR", text=utterance, source="SIMULATED")
    if call.status == VoiceCallStatus.AI_NEGOTIATING:
        bundle = await _bundle(db, call)
        turn = await manager.finish_vendor(build_context(bundle, call))
        await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=turn.say, source="AI")
        await move_vendor_to_hold(db, call)
    if call.status == VoiceCallStatus.WAITING_FOR_BUYER:
        await place_buyer_call(db, call)
    if call.status == VoiceCallStatus.CALLING_BUYER and call.buyer_leg_id:
        await handle_provider_event(
            db, ProviderEvent(type="call.answered", call_id=call.id, role="BUYER", leg_id=call.buyer_leg_id)
        )
        await opening_turn(db, call, "BUYER")  # disclosure + summary + decision question
        await handle_speech(db, call=call, role="BUYER", text=buyer_reply or "Yes, I approve. Connect the vendor.", source="SIMULATED")
    if call.status == VoiceCallStatus.CONFERENCE_ACTIVE:
        bundle = await _bundle(db, call)
        opening = await manager.conference_opening(build_context(bundle, call))
        await add_transcript(db, call, speaker=VoiceParticipantType.AI_AGENT, text=opening.say, source="AI")
        await finalize_call(db, call, status=VoiceCallStatus.COMPLETED, outcome="simulated_conference_completed")
    elif call.status not in TERMINAL_STATUSES:
        await finalize_call(db, call, status=VoiceCallStatus.FAILED, outcome="simulation_incomplete")
    await db.flush()
    return call


async def _job_simulate_call(db: AsyncSession, job: VoiceJob) -> None:
    if not job.call_id:
        return
    call = (await db.execute(select(VoiceCall).where(VoiceCall.id == job.call_id))).scalar_one_or_none()
    if call is not None:
        await simulate_call(
            db,
            call,
            vendor_script=job.payload_json.get("vendor_script"),
            buyer_reply=job.payload_json.get("buyer_reply"),
        )


JOB_HANDLERS: dict[VoiceJobType, voice_jobs.JobHandler] = {
    VoiceJobType.START_VENDOR_CALL: _job_start_vendor_call,
    VoiceJobType.PLACE_BUYER_CALL: _job_place_buyer_call,
    VoiceJobType.HOLD_TIMEOUT: _job_hold_timeout,
    VoiceJobType.RETRY_CALL: _job_retry_call,
    VoiceJobType.FINALIZE_CALL: _job_finalize_call,
    VoiceJobType.POLL_PROVIDER: _job_poll_provider,
    VoiceJobType.TRANSCRIBE_RECORDING: _job_transcribe_recording,
    VoiceJobType.SIMULATE_CALL: _job_simulate_call,
}


__all__ = [
    "ACTIVE_STATUSES",
    "ALLOWED_TRANSITIONS",
    "JOB_HANDLERS",
    "TERMINAL_STATUSES",
    "build_context",
    "build_procurement_summary",
    "buyer_decision",
    "call_out",
    "calling_window_open",
    "campaign_detail",
    "campaign_out",
    "create_campaign",
    "dashboard",
    "end_conference",
    "finalize_call",
    "gather_url",
    "get_call_quotation",
    "get_transcript",
    "handle_provider_event",
    "handle_speech",
    "hold_music_url",
    "hold_timeout",
    "join_buyer_to_conference",
    "leg_url",
    "list_calls",
    "list_campaigns",
    "list_quotations",
    "load_call",
    "load_campaign",
    "load_conference",
    "move_vendor_to_hold",
    "opening_turn",
    "pause_call",
    "place_buyer_call",
    "preview_vendors",
    "provider",
    "purge_expired",
    "quotation_out",
    "record_manual_negotiation",
    "request_phone_verification",
    "resume_call",
    "retry_call",
    "rfq_comparison",
    "rfq_summary",
    "set_ai_state",
    "simulate_call",
    "speak_in_conference",
    "start_campaign",
    "start_vendor_call",
    "stream_url",
    "verify_leg_token",
    "verify_phone",
    "verify_quotation_fields",
    "verify_webhook_token",
    "voice_config",
    "webhook_url",
]
