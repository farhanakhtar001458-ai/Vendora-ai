"""Integration tests for AI voice procurement with the mock telephony provider.

No test places a real call: `VOICE_PROVIDER=mock` and every provider call is recorded in
memory. The tests assert the mandated sequence — vendor on hold in the bridge while the
buyer is dialled, buyer joins the same bridge only after explicit approval.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select, text

from app.enums import (
    VoiceBuyerDecision,
    VoiceCallStatus,
    VoiceCampaignStatus,
    VoiceConferenceStatus,
    VoiceConsentType,
    VoiceParticipantType,
)
from app.models import Organization, PurchaseOrder, Quote, Rfq, User, Vendor, VoiceCall, VoiceParticipant
from app.services import voice_jobs
from app.services import voice_service as voice
from app.voice.telephony import ProviderEvent, reset_mock_telephony

VENDOR_SCRIPT = [
    "Yes, this is the vendor. You may record the call.",
    "Yes we can supply. Unit price is Rs 1,250 per piece, GST 18% extra, delivery within 7 days, "
    "warranty 12 months, payment 30 days credit, 500 pieces.",
    "Freight is Rs 2,000. Minimum order is 100 pieces.",
    "We are ISO 9001 certified. The price is negotiable.",
    "Bulk discount is available.",
    "I don't know about other charges or taxes.",
    "Yes, that is correct.",
    "Our best price is Rs 1,200 per piece.",
    "That is final.",
]


@pytest.fixture
def mock_telephony():
    return reset_mock_telephony()


async def _org_and_admin(db):
    org = (await db.execute(select(Organization).where(Organization.name == "Northforge Industries"))).scalar_one()
    admin = (await db.execute(select(User).where(User.email == "admin@northforge.example"))).scalar_one()
    return org, admin


async def _make_vendor(db, org_id, *, name: str, phone: str | None = "+919820011001", consent: bool = True, **kwargs) -> Vendor:
    vendor = Vendor(
        org_id=org_id,
        company_name=name,
        contact_name="Vendor Contact",
        category=kwargs.pop("category", "Steel"),
        city=kwargs.pop("city", "Mumbai"),
        rating=kwargs.pop("rating", Decimal("4.5")),
        avg_delivery_days=kwargs.pop("avg_delivery_days", 6),
        phone=phone,
        phone_masked="+91••••••1001" if phone else None,
        voice_consent=consent,
        voice_consent_at=None,
        voice_consent_source="test",
        **kwargs,
    )
    db.add(vendor)
    await db.flush()
    return vendor


async def _make_rfq(db, org_id, user_id, **kwargs) -> Rfq:
    rfq = Rfq(
        org_id=org_id,
        created_by=user_id,
        rfq_code=f"VND-RFQ-2026-{uuid.uuid4().int % 100000:05d}",
        title=kwargs.pop("title", "Voice procurement test"),
        item_name=kwargs.pop("item_name", "MS Angle 50x50x5mm"),
        quantity=kwargs.pop("quantity", Decimal("500")),
        unit=kwargs.pop("unit", "PCS"),
        specs=kwargs.pop("specs", "IS 2062 E250A"),
        target_budget=kwargs.pop("target_budget", Decimal("700000")),
        deadline=kwargs.pop("deadline", date(2099, 12, 31)),
        status=kwargs.pop("status", "DISPATCHED"),
        **kwargs,
    )
    db.add(rfq)
    await db.flush()
    return rfq


async def _verified_campaign(db, org, admin, rfq, vendor_ids, *, target=Decimal("1200")):
    # Fresh state for the shared demo admin: drop earlier codes so the per-user request
    # limit (3 per 15 minutes) is not hit by the test suite itself.
    await db.execute(
        delete(voice.VoicePhoneVerification).where(voice.VoicePhoneVerification.user_id == admin.id)
    )
    result = await voice.request_phone_verification(db, org=org, user=admin, phone="+919820022002")
    await voice.verify_phone(db, org=org, user=admin, code=result["debug_code"])
    campaign = await voice.create_campaign(
        db,
        org=org,
        user=admin,
        rfq_id=rfq.id,
        vendor_ids=vendor_ids,
        target_unit_price=target,
        requirements={"delivery_location": "Mumbai"},
    )
    return campaign


async def _run_vendor_conversation(db, call, script=VENDOR_SCRIPT):
    for utterance in script:
        if call.status in voice.TERMINAL_STATUSES or call.status == VoiceCallStatus.WAITING_FOR_BUYER:
            break
        await voice.handle_speech(db, call=call, role="VENDOR", text=utterance, source="SIMULATED")


# --------------------------------------------------------------------------- #
# Discovery and campaign creation
# --------------------------------------------------------------------------- #


async def test_discovery_explains_scores_and_exclusions(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    good = await _make_vendor(db_session, org.id, name="Callable Steel")
    no_phone = await _make_vendor(db_session, org.id, name="No Phone Steel", phone=None)
    no_consent = await _make_vendor(db_session, org.id, name="No Consent Steel", consent=False)
    await _make_vendor(db_session, org.id, name="Big MOQ Steel", min_order_quantity=Decimal("5000"))
    rows = await voice.preview_vendors(db_session, org_id=org.id, rfq_id=rfq.id)
    by_name = {row["company_name"]: row for row in rows}
    assert by_name["Callable Steel"]["eligible"] is True
    assert by_name["Callable Steel"]["reasons"]
    assert by_name["Callable Steel"]["phone_masked"] and "1001" in by_name["Callable Steel"]["phone_masked"]
    assert by_name["No Phone Steel"]["eligible"] is False
    assert "phone" in by_name["No Phone Steel"]["exclusion_reason"].lower()
    assert by_name["No Consent Steel"]["eligible"] is False
    assert "consent" in by_name["No Consent Steel"]["exclusion_reason"].lower()
    assert by_name["Big MOQ Steel"]["eligible"] is False
    assert "MOQ" in by_name["Big MOQ Steel"]["exclusion_reason"]
    with pytest.raises(voice.VendoraHTTPError) as excinfo:
        await voice.create_campaign(db_session, org=org, user=admin, rfq_id=rfq.id, vendor_ids=[no_phone.id])
    assert excinfo.value.code == "VENDOR_NOT_CALLABLE"
    assert good.id and no_consent.id
    await db_session.rollback()


async def test_campaign_requires_verified_phone_and_explicit_confirmation(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Confirm Steel")
    campaign = await voice.create_campaign(db_session, org=org, user=admin, rfq_id=rfq.id, vendor_ids=[vendor.id])
    assert campaign.status == VoiceCampaignStatus.DRAFT
    with pytest.raises(voice.VendoraHTTPError) as excinfo:
        await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    assert excinfo.value.code == "BUYER_PHONE_NOT_VERIFIED"

    requested = await voice.request_phone_verification(db_session, org=org, user=admin, phone="9820022002")
    assert requested["phone_masked"] == "+91••••••2002"
    assert requested["debug_code"]
    verified = await voice.verify_phone(db_session, org=org, user=admin, code=requested["debug_code"])
    assert verified["verified"] is True and verified["campaigns_ready"] == 1
    await db_session.refresh(campaign)
    assert campaign.status == VoiceCampaignStatus.READY

    with pytest.raises(voice.VendoraHTTPError) as excinfo:
        await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=False)
    assert excinfo.value.code == "CONFIRMATION_REQUIRED"
    # Nothing was dialled.
    assert mock_telephony.calls == {}

    await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    assert campaign.status == VoiceCampaignStatus.RUNNING
    calls = (await db_session.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id))).scalars().all()
    assert len(calls) == 1 and calls[0].status == VoiceCallStatus.PENDING
    assert calls[0].is_simulated is True  # mock provider
    await db_session.rollback()


async def test_campaign_creation_is_idempotent(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Idempotent Steel")
    first = await voice.create_campaign(
        db_session, org=org, user=admin, rfq_id=rfq.id, vendor_ids=[vendor.id], idempotency_key="key-1"
    )
    second = await voice.create_campaign(
        db_session, org=org, user=admin, rfq_id=rfq.id, vendor_ids=[vendor.id], idempotency_key="key-1"
    )
    assert first.id == second.id
    await db_session.rollback()


# --------------------------------------------------------------------------- #
# The mandated call sequence
# --------------------------------------------------------------------------- #


async def test_full_call_sequence_vendor_hold_then_buyer_joins_same_bridge(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Sequence Steel")
    campaign = await _verified_campaign(db_session, org, admin, rfq, [vendor.id])
    await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    call = (await db_session.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id))).scalar_one()

    # 1. AI calls the vendor.
    assert await voice_jobs.run_due_jobs(db_session) == 1
    assert call.status == VoiceCallStatus.RINGING_VENDOR
    vendor_leg = call.vendor_leg_id
    assert mock_telephony.call_status(vendor_leg) == "ringing"
    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=vendor_leg, role="VENDOR"))
    assert call.status == VoiceCallStatus.VENDOR_CONNECTED

    # 2. Disclosure, then the vendor states the quotation.
    opening = await voice.opening_turn(db_session, call, "VENDOR")
    assert "AI" in opening.say
    await _run_vendor_conversation(db_session, call)

    # 3. Vendor is on hold on the bridge — never disconnected.
    assert call.status == VoiceCallStatus.WAITING_FOR_BUYER
    conference = await voice._conference_for_call(db_session, call.id)
    assert conference is not None and conference.status == VoiceConferenceStatus.VENDOR_ON_HOLD
    assert mock_telephony.calls[vendor_leg]["status"] == "in-progress"
    assert mock_telephony.calls[vendor_leg]["on_hold"] is True
    assert call.hold_deadline_at is not None

    # 4. AI calls the buyer while the vendor is still connected and on hold.
    assert await voice_jobs.run_due_jobs(db_session, limit=1) >= 1
    assert call.status == VoiceCallStatus.CALLING_BUYER
    buyer_leg = call.buyer_leg_id
    assert buyer_leg and buyer_leg != vendor_leg
    assert mock_telephony.calls[vendor_leg]["status"] == "in-progress"
    assert ("hangup", vendor_leg, {}) not in mock_telephony.actions

    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=buyer_leg, role="BUYER"))
    assert call.status == VoiceCallStatus.BUYER_CONNECTED
    summary_turn = await voice.opening_turn(db_session, call, "BUYER")
    assert "not verified" in summary_turn.say or "AI" in summary_turn.say
    assert call.status == VoiceCallStatus.BUYER_CONNECTED  # not connected to the vendor yet

    # 5. Explicit approval → the buyer joins the SAME bridge.
    await voice.handle_speech(db_session, call=call, role="BUYER", text="Yes, I approve. Connect the vendor.")
    assert call.status == VoiceCallStatus.CONFERENCE_ACTIVE
    assert call.buyer_decision == VoiceBuyerDecision.APPROVED
    assert conference.status == VoiceConferenceStatus.ACTIVE
    participants = mock_telephony.conferences[conference.provider_conference_id]["participants"]
    assert vendor_leg in participants and buyer_leg in participants
    assert participants[vendor_leg]["on_hold"] is False
    assert mock_telephony.calls[vendor_leg]["status"] == "in-progress"

    # 6. Completion: transcript, quotation, negotiation outcome, summary — and no PO.
    await voice.finalize_call(db_session, call, status=VoiceCallStatus.COMPLETED, outcome="conference_completed")
    assert call.status == VoiceCallStatus.COMPLETED
    assert call.procurement_summary_json["purchase_order"]["created"] is False
    assert call.procurement_summary_json["buyer"]["approved_conference_join"] is True
    quotation = await voice._latest_quotation(db_session, call.id)
    assert quotation is not None
    assert quotation.unit_price == Decimal("1200")  # negotiated down from 1,250
    assert quotation.gst_percent == Decimal("18")
    assert quotation.delivery_days == 7
    assert quotation.warranty_months == 12
    assert quotation.moq == Decimal("100")
    assert quotation.freight_cost == Decimal("2000")
    assert quotation.certification == "ISO 9001"
    assert "other_charges" in quotation.not_provided_json
    assert quotation.source == "SIMULATED"
    assert call.negotiation_outcome_json["final_unit_price"] == "1200.00"
    assert any(event["type"] == "PRICE_AGREED" for event in call.negotiation_outcome_json["events"])
    po_count = (
        await db_session.execute(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.rfq_id == rfq.id))
    ).scalar_one()
    assert po_count == 0
    # A simulated call never mirrors into `quotes`.
    assert quotation.quote_id is None
    transcript = await voice.get_transcript(db_session, org_id=org.id, call_id=call.id)
    speakers = {row["speaker"] for row in transcript}
    assert {VoiceParticipantType.VENDOR.value, VoiceParticipantType.BUYER.value, VoiceParticipantType.AI_AGENT.value} <= speakers
    consents = (
        await db_session.execute(select(voice.VoiceConsent).where(voice.VoiceConsent.call_id == call.id))
    ).scalars().all()
    assert {consent.consent_type for consent in consents} >= {
        VoiceConsentType.AI_DISCLOSURE,
        VoiceConsentType.RECORDING,
        VoiceConsentType.CONFERENCE_JOIN,
    }
    await db_session.rollback()


async def test_buyer_decline_releases_the_vendor_with_an_announcement(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Decline Steel")
    campaign = await _verified_campaign(db_session, org, admin, rfq, [vendor.id])
    await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    call = (await db_session.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id))).scalar_one()
    await voice_jobs.run_due_jobs(db_session)
    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=call.vendor_leg_id, role="VENDOR"))
    await voice.opening_turn(db_session, call, "VENDOR")
    await _run_vendor_conversation(db_session, call)
    assert call.status == VoiceCallStatus.WAITING_FOR_BUYER
    await voice_jobs.run_due_jobs(db_session, limit=1)
    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=call.buyer_leg_id, role="BUYER"))
    await voice.opening_turn(db_session, call, "BUYER")

    await voice.handle_speech(db_session, call=call, role="BUYER", text="No, do not connect.")
    assert call.status == VoiceCallStatus.COMPLETED
    assert call.buyer_decision == VoiceBuyerDecision.DECLINED
    assert call.outcome == "buyer_declined"
    vendor_actions = [action for action, target, _ in mock_telephony.actions if target == call.vendor_leg_id]
    assert "say" in vendor_actions and "hangup" in vendor_actions
    assert mock_telephony.call_status(call.vendor_leg_id) == "completed"
    assert call.procurement_summary_json["purchase_order"]["created"] is False
    await db_session.rollback()


async def test_dashboard_approval_dials_the_buyer_and_unclear_answers_never_connect(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Dashboard Steel")
    campaign = await _verified_campaign(db_session, org, admin, rfq, [vendor.id])
    await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    call = (await db_session.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id))).scalar_one()
    await voice_jobs.run_due_jobs(db_session)
    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=call.vendor_leg_id, role="VENDOR"))
    await voice.opening_turn(db_session, call, "VENDOR")
    await _run_vendor_conversation(db_session, call)
    assert call.status == VoiceCallStatus.WAITING_FOR_BUYER

    # Pause defers the buyer call; resume dials it.
    await voice.pause_call(db_session, org=org, user=admin, call=call)
    await voice_jobs.run_due_jobs(db_session)
    assert call.status == VoiceCallStatus.WAITING_FOR_BUYER and call.buyer_leg_id is None
    await voice.resume_call(db_session, org=org, user=admin, call=call)
    await voice_jobs.run_due_jobs(db_session)
    assert call.status == VoiceCallStatus.CALLING_BUYER

    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=call.buyer_leg_id, role="BUYER"))
    await voice.opening_turn(db_session, call, "BUYER")
    for answer in ("I am not sure", "maybe later or not", "hmm"):
        await voice.handle_speech(db_session, call=call, role="BUYER", text=answer)
    assert call.status == VoiceCallStatus.CALLBACK_REQUIRED
    assert call.buyer_decision == VoiceBuyerDecision.CALL_LATER
    conference = await voice._conference_for_call(db_session, call.id)
    assert conference.status != VoiceConferenceStatus.ACTIVE
    await db_session.rollback()


# --------------------------------------------------------------------------- #
# HTTP API
# --------------------------------------------------------------------------- #


async def test_api_config_and_dashboard_expose_no_secrets(client, admin_headers):
    config = await client.get("/api/v1/voice-procurement/config", headers=admin_headers)
    assert config.status_code == 200, config.text
    body = config.json()
    assert body["provider"] == "mock" and body["is_mock"] is True
    assert len(body["statuses"]) == 13
    assert "PENDING" in body["statuses"] and "CONFERENCE_ACTIVE" in body["statuses"]
    assert "twilio_auth_token" not in config.text and "voice_webhook_secret" not in config.text

    dashboard = await client.get("/api/v1/voice-procurement/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200
    data = dashboard.json()
    assert len(data["kpis"]) == 7
    assert set(data["status_counts"]) == set(body["statuses"])
    assert data["status_counts"]["CONFERENCE_ACTIVE"] >= 0


async def test_api_campaign_lifecycle_and_tenant_isolation(client, buyer_headers, approver_headers, other_org_headers, db_session):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="API Steel")
    await db_session.commit()

    discovery = await client.get(f"/api/v1/voice-procurement/rfqs/{rfq.id}/vendors", headers=buyer_headers)
    assert discovery.status_code == 200
    assert any(row["company_name"] == "API Steel" and row["eligible"] for row in discovery.json()["items"])
    assert all("+919820011001" not in str(row) for row in discovery.json()["items"])

    # APPROVER may read but not act.
    forbidden = await client.post(
        "/api/v1/voice-procurement/campaigns",
        json={"rfq_id": str(rfq.id), "vendor_ids": [str(vendor.id)]},
        headers=approver_headers,
    )
    assert forbidden.status_code == 403

    created = await client.post(
        "/api/v1/voice-procurement/campaigns",
        json={"rfq_id": str(rfq.id), "vendor_ids": [str(vendor.id)], "requirements": {"delivery_location": "Pune"}},
        headers={**buyer_headers, "Idempotency-Key": "api-key-1"},
    )
    assert created.status_code == 201, created.text
    campaign = created.json()
    assert campaign["status"] == "DRAFT"
    again = await client.post(
        "/api/v1/voice-procurement/campaigns",
        json={"rfq_id": str(rfq.id), "vendor_ids": [str(vendor.id)]},
        headers={**buyer_headers, "Idempotency-Key": "api-key-1"},
    )
    assert again.json()["id"] == campaign["id"]

    # Not verified yet → cannot start.
    blocked = await client.post(
        f"/api/v1/voice-procurement/campaigns/{campaign['id']}/start", json={"confirm": True}, headers=buyer_headers
    )
    assert blocked.status_code == 409 and blocked.json()["code"] == "BUYER_PHONE_NOT_VERIFIED"

    # Another tenant cannot see it.
    other = await client.get(f"/api/v1/voice-procurement/campaigns/{campaign['id']}", headers=other_org_headers)
    assert other.status_code == 404
    listing = await client.get("/api/v1/voice-procurement/campaigns", headers=other_org_headers)
    assert listing.status_code == 200 and listing.json()["total"] == 0

    # Verification, then explicit confirmation.
    request = await client.post(
        "/api/v1/voice-procurement/buyer-phone/request-verification", json={"phone": "9820022002"}, headers=buyer_headers
    )
    assert request.status_code == 200
    verify = await client.post(
        "/api/v1/voice-procurement/buyer-phone/verify",
        json={"code": request.json()["debug_code"]},
        headers=buyer_headers,
    )
    assert verify.status_code == 200 and verify.json()["verified"] is True
    no_confirm = await client.post(
        f"/api/v1/voice-procurement/campaigns/{campaign['id']}/start", json={"confirm": False}, headers=buyer_headers
    )
    assert no_confirm.status_code == 400 and no_confirm.json()["code"] == "CONFIRMATION_REQUIRED"
    started = await client.post(
        f"/api/v1/voice-procurement/campaigns/{campaign['id']}/start", json={"confirm": True}, headers=buyer_headers
    )
    assert started.status_code == 200 and started.json()["status"] == "RUNNING"
    detail = await client.get(f"/api/v1/voice-procurement/campaigns/{campaign['id']}", headers=buyer_headers)
    assert detail.status_code == 200
    assert detail.json()["calls"][0]["status"] == "PENDING"
    assert detail.json()["calls"][0]["vendor_phone_masked"] == "+91••••••1001"
    assert "+919820011001" not in detail.text

    cancelled = await client.post(
        f"/api/v1/voice-procurement/campaigns/{campaign['id']}/cancel",
        json={"reason": "test cleanup"},
        headers=buyer_headers,
    )
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"


async def test_api_simulate_runs_the_mock_call_and_reports_real_statuses(client, buyer_headers, db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Simulated Steel")
    await db_session.commit()
    request = await client.post(
        "/api/v1/voice-procurement/buyer-phone/request-verification", json={"phone": "9820022002"}, headers=buyer_headers
    )
    await client.post(
        "/api/v1/voice-procurement/buyer-phone/verify",
        json={"code": request.json()["debug_code"]},
        headers=buyer_headers,
    )
    campaign = (
        await client.post(
            "/api/v1/voice-procurement/campaigns",
            json={"rfq_id": str(rfq.id), "vendor_ids": [str(vendor.id)], "target_unit_price": "1200"},
            headers=buyer_headers,
        )
    ).json()
    await client.post(
        f"/api/v1/voice-procurement/campaigns/{campaign['id']}/start", json={"confirm": True}, headers=buyer_headers
    )
    calls = (await client.get("/api/v1/voice-procurement/calls", headers=buyer_headers)).json()["items"]
    call_id = next(item["id"] for item in calls if item["campaign_id"] == campaign["id"])

    simulated = await client.post(
        f"/api/v1/voice-procurement/calls/{call_id}/simulate",
        json={"vendor_script": VENDOR_SCRIPT, "buyer_reply": "Yes, I approve."},
        headers=buyer_headers,
    )
    assert simulated.status_code == 200, simulated.text
    body = simulated.json()
    assert body["status"] == "COMPLETED"
    assert body["is_simulated"] is True
    assert body["conference"]["status"] == "COMPLETED"

    quotation = (await client.get(f"/api/v1/voice-procurement/calls/{call_id}/quotation", headers=buyer_headers)).json()
    assert quotation["quotation"]["unit_price"] == "1200.00"
    assert quotation["quotation"]["source"] == "SIMULATED"
    assert "other_charges" in quotation["quotation"]["not_provided"]

    transcript = (await client.get(f"/api/v1/voice-procurement/calls/{call_id}/transcript", headers=buyer_headers)).json()
    assert transcript["total"] >= 10
    comparison = (
        await client.get(f"/api/v1/voice-procurement/rfqs/{rfq.id}/comparison", headers=buyer_headers)
    ).json()
    assert comparison["recommended_vendor_id"] is None
    assert comparison["includes_simulated"] is True
    summary = (await client.get(f"/api/v1/voice-procurement/rfqs/{rfq.id}/summary", headers=buyer_headers)).json()
    assert summary["purchase_orders_created"] == 0
    assert summary["calls"][0]["purchase_order"]["created"] is False


async def test_simulation_can_take_over_a_call_that_is_already_ringing(db_session, mock_telephony):
    """With the worker running, the mock leg is already ringing when the user clicks Simulate."""
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Ringing Steel")
    campaign = await _verified_campaign(db_session, org, admin, rfq, [vendor.id])
    await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    call = (await db_session.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id))).scalar_one()
    await voice_jobs.run_due_jobs(db_session)
    assert call.status == VoiceCallStatus.RINGING_VENDOR
    first_leg = call.vendor_leg_id
    await voice.simulate_call(db_session, call, vendor_script=VENDOR_SCRIPT, buyer_reply="Yes, I approve.")
    assert call.status == VoiceCallStatus.COMPLETED
    assert call.vendor_leg_id == first_leg  # the ringing leg was reused, not redialled
    assert call.buyer_decision == VoiceBuyerDecision.APPROVED
    with pytest.raises(voice.VendoraHTTPError) as excinfo:
        await voice.simulate_call(db_session, call)
    assert excinfo.value.code == "CALL_NOT_SIMULATABLE"
    await db_session.rollback()


async def test_api_records_manual_negotiation_and_verified_fields(client, buyer_headers, db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Negotiation Steel")
    campaign = await _verified_campaign(db_session, org, admin, rfq, [vendor.id])
    await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    call = (await db_session.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id))).scalar_one()
    await voice_jobs.run_due_jobs(db_session)
    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=call.vendor_leg_id, role="VENDOR"))
    await voice.opening_turn(db_session, call, "VENDOR")
    await _run_vendor_conversation(db_session, call)
    await db_session.commit()

    result = await client.post(
        f"/api/v1/voice-procurement/calls/{call.id}/negotiations",
        json={
            "event_type": "PRICE_AGREED",
            "field_name": "unit_price",
            "previous_value": "1200",
            "new_value": "1150",
            "proposed_by": "BUYER",
            "accepted": True,
            "notes": "Agreed on the conference",
        },
        headers=buyer_headers,
    )
    assert result.status_code == 201, result.text
    assert result.json()["quotation"]["unit_price"] == "1150.00"
    quotation_id = result.json()["quotation"]["id"]
    verified = await client.post(
        f"/api/v1/voice-procurement/quotations/{quotation_id}/verify",
        json={"fields": {"gst_percent": "GSTIN on file matches the vendor master"}},
        headers=buyer_headers,
    )
    assert verified.status_code == 200
    assert "gst_percent" in verified.json()["verified"]
    missing = await client.post(
        f"/api/v1/voice-procurement/quotations/{quotation_id}/verify",
        json={"fields": {"other_charges": "not stated"}},
        headers=buyer_headers,
    )
    assert missing.status_code == 422 and missing.json()["code"] == "FIELD_NOT_PROVIDED"

    await client.post(f"/api/v1/voice-procurement/campaigns/{campaign.id}/cancel", json={}, headers=buyer_headers)


async def test_vendor_voice_fields_are_editable_and_masked(client, buyer_headers, db_session):
    created = await client.post(
        "/api/v1/vendors",
        json={
            "company_name": "Voice Ready Steel",
            "contact_name": "Rakesh Shah",
            "city": "Indore",
            "phone": "98200 11001",
            "voice_consent": True,
            "min_order_quantity": 50,
            "availability_status": "available",
        },
        headers=buyer_headers,
    )
    assert created.status_code == 201, created.text
    vendor = created.json()
    assert vendor["phone_masked"] == "+91••••••1001"
    assert "9820011001" not in created.text
    assert vendor["voice_consent"] is True and vendor["voice_consent_at"]
    assert vendor["min_order_quantity"] == 50
    assert vendor["availability_status"] == "AVAILABLE"
    # Encrypted at rest: the stored value is ciphertext, never the digits.
    stored = (
        await db_session.execute(text("SELECT phone FROM vendors WHERE id = :id"), {"id": uuid.UUID(vendor["id"]).hex})
    ).scalar_one()
    assert stored and "9820011001" not in stored and stored != "+919820011001"

    # Editing without a phone keeps the number; consent can be withdrawn.
    updated = await client.patch(
        f"/api/v1/vendors/{vendor['id']}", json={"voice_consent": False, "city": "Pune"}, headers=buyer_headers
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["phone_masked"] == "+91••••••1001"
    assert updated.json()["voice_consent"] is False and updated.json()["voice_consent_at"] is None

    # An invalid number is rejected; an explicit null clears the number.
    bad = await client.patch(f"/api/v1/vendors/{vendor['id']}", json={"phone": "12345"}, headers=buyer_headers)
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_PHONE"
    cleared = await client.patch(f"/api/v1/vendors/{vendor['id']}", json={"phone": None}, headers=buyer_headers)
    assert cleared.status_code == 200 and cleared.json()["phone_masked"] is None

    # The number is gone, so the vendor can no longer be discovered for a voice call.
    raw = (
        await db_session.execute(text("SELECT phone FROM vendors WHERE id = :id"), {"id": uuid.UUID(vendor["id"]).hex})
    ).scalar_one()
    assert raw is None
    await client.delete(f"/api/v1/vendors/{vendor['id']}", headers=buyer_headers)


async def test_production_refuses_to_store_a_phone_without_an_encryption_key(client, buyer_headers, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "voice_encryption_key", "")
    monkeypatch.setattr(settings, "env", "production")
    blocked = await client.post(
        "/api/v1/vendors", json={"company_name": "No Key Metals", "phone": "9820011009"}, headers=buyer_headers
    )
    assert blocked.status_code == 503 and blocked.json()["code"] == "VOICE_ENCRYPTION_KEY_MISSING"
    # Vendors without a number are unaffected.
    ok = await client.post("/api/v1/vendors", json={"company_name": "No Key Metals"}, headers=buyer_headers)
    assert ok.status_code == 201 and ok.json()["phone_masked"] is None
    await client.delete(f"/api/v1/vendors/{ok.json()['id']}", headers=buyer_headers)


async def test_phone_numbers_are_encrypted_at_rest(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    vendor = await _make_vendor(db_session, org.id, name="Encrypted Steel", phone="+919820033003")
    await db_session.flush()
    raw = (
        await db_session.execute(
            select(voice.Vendor.phone).where(voice.Vendor.id == vendor.id)  # type: ignore[attr-defined]
        )
    ).scalar_one()
    assert raw == "+919820033003"  # decrypted through the ORM type
    participants = (
        await db_session.execute(select(VoiceParticipant).where(VoiceParticipant.org_id == org.id))
    ).scalars().all()
    assert all(participant.phone_masked is None or "•" in participant.phone_masked for participant in participants)
    await db_session.rollback()


async def test_quote_mirroring_requires_complete_quotations(db_session, mock_telephony):
    org, admin = await _org_and_admin(db_session)
    rfq = await _make_rfq(db_session, org.id, admin.id)
    vendor = await _make_vendor(db_session, org.id, name="Mirror Steel")
    campaign = await _verified_campaign(db_session, org, admin, rfq, [vendor.id])
    await voice.start_campaign(db_session, org=org, user=admin, campaign=campaign, confirm=True)
    call = (await db_session.execute(select(VoiceCall).where(VoiceCall.campaign_id == campaign.id))).scalar_one()
    call.is_simulated = False  # pretend a real provider for the mirroring rule
    await voice_jobs.run_due_jobs(db_session)
    await voice.handle_provider_event(db_session, ProviderEvent(type="call.answered", leg_id=call.vendor_leg_id, role="VENDOR"))
    await voice.opening_turn(db_session, call, "VENDOR")
    await _run_vendor_conversation(
        db_session,
        call,
        script=[
            "Yes, this is the vendor.",
            "Unit price is Rs 1,250 per piece, GST 18%, 500 pieces.",
            "Delivery within 7 days, payment 30 days credit.",
            "Yes that is correct.",
            "That is final.",
        ],
    )
    # Freight was never stated: the quotation must not be mirrored with a zero freight.
    await voice.finalize_call(db_session, call, status=VoiceCallStatus.COMPLETED, outcome="done")
    quotation = await voice._latest_quotation(db_session, call.id)
    assert quotation is not None and quotation.freight_cost is None
    assert "freight_cost" in quotation.not_provided_json
    assert quotation.quote_id is None
    quotes = (await db_session.execute(select(Quote).where(Quote.rfq_id == rfq.id))).scalars().all()
    assert quotes == []
    await db_session.rollback()
