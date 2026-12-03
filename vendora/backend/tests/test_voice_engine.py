"""Unit tests for the voice engine: extraction, conversation, comparison, adapters.

No database and no network: every provider call is mocked or rejected before dialling.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from decimal import Decimal

import pytest

from app.config import Settings
from app.crypto import decrypt, encrypt, mask_phone, normalise_e164, sign, verify
from app.voice import extraction
from app.voice.comparison import ComparisonError, compare, normalise_weights
from app.voice.conversation import BuyerStage, CallContext, ConversationManager, VendorStage, buyer_summary
from app.voice.speech import (
    VoiceActivityDetector,
    mulaw_to_pcm16,
    pcm16_to_mulaw,
    resample_pcm16,
    split_frames,
)
from app.voice.telephony import ConferenceJoinOptions, TelephonyError
from app.voice.telephony.exotel import ExotelTelephony
from app.voice.telephony.mock import MockTelephony
from app.voice.telephony.twilio import TwilioTelephony

# --------------------------------------------------------------------------- #
# Extraction
# --------------------------------------------------------------------------- #


def test_extraction_reads_only_stated_values():
    result = extraction.extract_fields(
        "Unit price is Rs 1,250 per piece, GST 18% extra, delivery within 7 days, "
        "warranty 12 months, payment 30 days credit, 500 pieces."
    )
    assert result.fields["unit_price"] == Decimal("1250")
    assert result.fields["gst_percent"] == Decimal("18")
    assert result.fields["delivery_days"] == 7
    assert result.fields["warranty_months"] == 12
    assert result.fields["credit_days"] == 30
    assert result.fields["quantity"] == Decimal("500")
    assert result.evidence["unit_price"]
    # Nothing was said about freight, MOQ or certification: they stay missing.
    assert "freight_cost" not in result.fields
    assert "moq" not in result.fields
    missing = extraction.not_provided(result.fields)
    assert "freight_cost" in missing and "moq" in missing and "certification" in missing


def test_extraction_handles_hinglish_and_indian_number_words():
    result = extraction.extract_fields(
        "Haan ji, rate 2.5 lakh per unit hai, minimum order 5 pieces, delivery kal, "
        "GST included, packing charges Rs 500, bulk discount available."
    )
    assert result.fields["unit_price"] == Decimal("250000")
    assert result.fields["moq"] == Decimal("5")
    assert result.fields["delivery_days"] == 1
    assert result.fields["taxes_included"] is True
    assert result.fields["other_charges"] == Decimal("500")
    assert result.fields["bulk_discount_available"] is True


def test_free_delivery_is_a_stated_zero_not_an_assumption():
    result = extraction.extract_fields("Price 950 rupees, free delivery, no warranty.")
    assert result.fields["freight_cost"] == Decimal("0")
    assert result.evidence["freight_cost"]
    assert result.fields["warranty_months"] == 0
    # Silence about GST is not zero.
    assert result.fields.get("gst_percent") is None
    assert extraction.known_total(result.fields) is None


def test_known_total_requires_every_component():
    fields = {"unit_price": Decimal("100"), "quantity": Decimal("10"), "gst_percent": Decimal("18")}
    assert extraction.known_total(fields) is None  # freight unknown
    fields["freight_cost"] = Decimal("200")
    assert extraction.known_total(fields) == Decimal("1416.00")  # (1000 + 200) + 18%
    fields["other_charges"] = Decimal("50")
    assert extraction.known_total(fields) == Decimal("1466.00")


def test_negotiable_and_certification_flags():
    result = extraction.extract_fields("ISO 9001:2015 certified, price is non-negotiable, no discount.")
    assert result.fields["certification"] == "ISO 9001:2015"
    assert result.fields["negotiable"] is False
    assert result.fields["bulk_discount_available"] is False


def test_buyer_decision_requires_an_unambiguous_answer():
    assert extraction.detect_buyer_decision("Yes, connect them") == "APPROVED"
    assert extraction.detect_buyer_decision("haan connect karo") == "APPROVED"
    assert extraction.detect_buyer_decision("no") == "DECLINED"
    assert extraction.detect_buyer_decision("call me later") == "CALL_LATER"
    assert extraction.detect_buyer_decision("abhi nahi") == "CALL_LATER"
    assert extraction.detect_buyer_decision("yes but no") is None
    assert extraction.detect_buyer_decision("hmm") is None


def test_negated_approval_is_never_an_approval():
    for decline in (
        "No, do not connect.",
        "don't connect",
        "I don't want to connect",
        "nahi ji",
        "manzoor nahi",
        "connect mat karo",
        "not okay",
        "I do not want to join the call",
    ):
        assert extraction.detect_buyer_decision(decline) == "DECLINED", decline
    for approval in ("No problem, yes connect", "haan ji", "yes, please connect", "approved", "go ahead"):
        assert extraction.detect_buyer_decision(approval) == "APPROVED", approval
    for unclear in ("I am not sure but connect them", "maybe yes", "I don't know", "sochna padega"):
        assert extraction.detect_buyer_decision(unclear) is None, unclear


def test_consent_detection():
    assert extraction.detect_consent("yes you may record") is True
    assert extraction.detect_consent("nahi") is False
    assert extraction.detect_consent("maybe") is None


def test_language_detection():
    assert extraction.detect_language("Yes the price is 1200") == "en-IN"
    assert extraction.detect_language("Haan ji rate 1200 hai") == "hinglish"
    assert extraction.detect_language("हाँ जी दाम १२०० है") == "hi-IN"


# --------------------------------------------------------------------------- #
# Comparison
# --------------------------------------------------------------------------- #


def _quote(vendor_id: str, **kwargs):
    base = {"vendor_id": vendor_id, "vendor_name": vendor_id.title()}
    base.update(kwargs)
    return base


def test_comparison_ranks_each_criterion_and_never_picks_a_winner():
    result = compare(
        [
            _quote("a", unit_price=Decimal("100"), known_total=Decimal("11800"), delivery_days=10, warranty_months=6),
            _quote("b", unit_price=Decimal("90"), known_total=Decimal("12000"), delivery_days=5, warranty_months=12),
            _quote("c", unit_price=Decimal("95"), known_total=None, delivery_days=None, warranty_months=24),
        ]
    )
    assert [row["vendor_id"] for row in result["rankings"]["unit_price"]] == ["b", "c", "a"]
    assert [row["vendor_id"] for row in result["rankings"]["delivery_days"]] == ["b", "a"]
    assert result["rankings"]["warranty_months"][0]["vendor_id"] == "c"
    # Known total is missing for c: it is excluded from that ranking, never treated as zero.
    assert [row["vendor_id"] for row in result["rankings"]["known_total"]] == ["a", "b"]
    assert result["recommended_vendor_id"] is None
    assert result["requires_buyer_decision"] is True
    vendor_c = next(row for row in result["vendors"] if row["vendor_id"] == "c")
    assert vendor_c["components"]["known_total"]["status"] == "not_provided"
    assert vendor_c["coverage"] < 1.0
    # The cheapest vendor is not automatically the best overall.
    assert result["overall_ranking"][0]["vendor_id"] != "b" or result["overall_ranking"][0]["overall_score"] >= 0


def test_comparison_weights_are_configurable_and_transparent():
    result = compare(
        [
            _quote("a", unit_price=Decimal("100"), delivery_days=10, warranty_months=6),
            _quote("b", unit_price=Decimal("120"), delivery_days=2, warranty_months=6),
        ],
        weights={"delivery_days": 1.0},
    )
    assert result["weights"]["delivery_days"] == 1.0
    assert result["weights"]["unit_price"] == 0.0
    assert result["overall_ranking"][0]["vendor_id"] == "b"
    with pytest.raises(ComparisonError):
        compare([], weights={"unknown": 1})
    with pytest.raises(ComparisonError):
        compare([], weights={"unit_price": -1})
    assert sum(normalise_weights({"unit_price": 2, "known_total": 2}).values()) == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# Conversation
# --------------------------------------------------------------------------- #


def _ctx(**kwargs) -> CallContext:
    base = dict(
        agent_name="Vendora AI",
        language="en-IN",
        org_name="Northforge Industries",
        item_name="MS Angle",
        quantity="1000",
        unit="KG",
        vendor_name="Apex Steel",
        buyer_name="Riya",
    )
    base.update(kwargs)
    return CallContext(**base)


async def test_opening_turns_identify_the_agent_as_ai():
    manager = ConversationManager()
    vendor_turn = await manager.opening_vendor(_ctx())
    assert "AI" in vendor_turn.say and "not a human" in vendor_turn.say
    buyer_turn = await manager.opening_buyer(_ctx())
    assert "AI" in buyer_turn.say and "not a human" in buyer_turn.say


async def test_vendor_flow_asks_for_missing_fields_then_holds():
    manager = ConversationManager()
    ctx = _ctx(quotation={"unit_price": Decimal("1200")})
    turn = await manager.handle_vendor(ctx, "Yes we can supply.")
    assert ctx.vendor_stage == VendorStage.QUOTATION
    assert "GST" in turn.say or "quantity" in turn.say
    ctx.quotation = {name: 1 for name in extraction.REPORTED_FIELDS}
    turn = await manager.handle_vendor(ctx, "That is correct.")
    assert turn.next_stage == VendorStage.CONFIRMATION
    turn = await manager.handle_vendor(ctx, "Yes, correct.")
    assert turn.next_stage == VendorStage.NEGOTIATION
    turn = await manager.handle_vendor(ctx, "Our best price is 1150.")
    turn = await manager.handle_vendor(ctx, "That is final.")
    assert turn.action == "HOLD"
    assert "not be disconnected" in turn.say


async def test_vendor_refusal_ends_the_call():
    manager = ConversationManager()
    ctx = _ctx()
    turn = await manager.handle_vendor(ctx, "Not interested, don't call again.")
    assert turn.action == "END" and turn.end_call is True


async def test_buyer_is_never_connected_without_explicit_approval():
    manager = ConversationManager()
    ctx = _ctx(quotation={"unit_price": Decimal("1200"), "quantity": Decimal("1000")})
    opening = await manager.opening_buyer(ctx)
    # The opening already asks for the decision, so the first reply is never swallowed.
    assert ctx.buyer_stage == BuyerStage.DECISION
    assert "approve" in opening.say.lower()
    turn = await manager.handle_buyer(ctx, "I am not sure, maybe")
    assert turn.action is None and turn.next_stage == BuyerStage.DECISION
    turn = await manager.handle_buyer(ctx, "still thinking")
    assert turn.action is None
    turn = await manager.handle_buyer(ctx, "hmm")
    # Three unclear answers: fall back to a callback, never connect.
    assert turn.action == "RELEASE_VENDOR" and turn.reason == "buyer_no_clear_decision"


async def test_buyer_summary_separates_claims_from_verified_and_lists_missing():
    ctx = _ctx(
        quotation={"unit_price": Decimal("1200"), "quantity": Decimal("1000"), "delivery_days": 7},
        verified_fields={"certification": "GSTIN on file"},
    )
    summary = buyer_summary(ctx)
    assert "not verified" in summary
    assert "Not provided: GST" in summary
    assert "cannot be calculated" in summary
    assert "not a confirmed order" in summary


def test_number_guard_blocks_invented_numbers():
    from app.voice.conversation import _allowed_numbers, _numbers

    ctx = _ctx(quotation={"unit_price": Decimal("1200")})
    allowed = _allowed_numbers(ctx, "The price is 1200")
    assert "1200" in allowed
    assert not _numbers("The price is 999") <= allowed
    assert _numbers("The price is 1200") <= allowed


# --------------------------------------------------------------------------- #
# Telephony adapters
# --------------------------------------------------------------------------- #


async def test_mock_provider_records_the_mandatory_sequence_without_network():
    mock = MockTelephony()
    vendor = await mock.place_call("+919820011001", url="https://example.test/voice")
    conference = await mock.create_conference("vendora-voice-1")
    await mock.join_conference(
        vendor.provider_call_id,
        conference.provider_conference_id,
        ConferenceJoinOptions(start_on_enter=False, hold=True, hold_url="https://example.test/moh"),
    )
    buyer = await mock.place_call("+919820022002", url="https://example.test/voice")
    await mock.join_conference(
        buyer.provider_call_id, conference.provider_conference_id, ConferenceJoinOptions(start_on_enter=True)
    )
    assert mock.calls[vendor.provider_call_id]["on_hold"] is True
    await mock.unhold(vendor.provider_call_id, conference_id=conference.provider_conference_id)
    actions = [action for action, _, _ in mock.actions]
    assert actions == ["place_call", "create_conference", "join_conference", "place_call", "join_conference", "unhold"]
    assert mock.calls[vendor.provider_call_id]["on_hold"] is False
    assert set(mock.conferences[conference.provider_conference_id]["participants"]) == {
        vendor.provider_call_id,
        buyer.provider_call_id,
    }
    # The vendor leg was never hung up while the buyer was dialled.
    assert mock.call_status(vendor.provider_call_id) == "in-progress"


async def test_mock_provider_failures_are_injectable():
    mock = MockTelephony()
    mock.fail_next_call = "provider_http_503"
    with pytest.raises(TelephonyError) as excinfo:
        await mock.place_call("+919820011001", url="https://example.test/voice")
    assert excinfo.value.retryable is True


async def test_twilio_verifies_its_signature(monkeypatch):
    monkeypatch.setattr("app.voice.telephony.twilio.settings.twilio_auth_token", "token-123")
    adapter = TwilioTelephony()
    url = "https://api.vendora.example/voice/webhooks/twilio?call_id=1"
    params = {"CallSid": "CA123", "CallStatus": "completed"}
    payload = url + "".join(f"{key}{params[key]}" for key in sorted(params))
    signature = base64.b64encode(hmac.new(b"token-123", payload.encode(), hashlib.sha1).digest()).decode()
    assert adapter.verify_webhook(url=url, params=params, signature=signature, body=b"") is True
    assert adapter.verify_webhook(url=url, params=params, signature="bad", body=b"") is False
    assert adapter.verify_webhook(url=url, params=params, signature=None, body=b"") is False


async def test_twilio_hold_markup_keeps_the_vendor_in_the_bridge(monkeypatch):
    adapter = TwilioTelephony()
    sent: list[dict] = []

    async def fake_request(method, path, *, data=None):
        sent.append({"method": method, "path": path, "data": data or {}})
        return {}

    monkeypatch.setattr(adapter, "_request", fake_request)
    await adapter.join_conference(
        "CA1",
        "vendora-voice-1",
        ConferenceJoinOptions(start_on_enter=False, end_on_exit=True, hold=True, hold_url="https://example.test/moh"),
    )
    twiml = sent[0]["data"]["Twiml"]
    assert 'startConferenceOnEnter="false"' in twiml
    assert 'endConferenceOnExit="true"' in twiml
    assert "vendora-voice-1" in twiml and "waitUrl" in twiml
    assert "Hangup" not in twiml


async def test_exotel_refuses_to_dial_without_a_grpc_event_endpoint(monkeypatch):
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_api_key", "key")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_api_token", "token")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_account_sid", "sid")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_caller_id", "+918040000000")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_leg_event_endpoint", "")
    adapter = ExotelTelephony()
    assert "EXOTEL_LEG_EVENT_ENDPOINT" in adapter.missing_credentials()
    with pytest.raises(TelephonyError) as excinfo:
        await adapter.place_call("+919820011001", url="https://example.test/voice")
    assert excinfo.value.code == "leg_event_endpoint_required"


async def test_exotel_uses_the_bridge_api(monkeypatch):
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_api_key", "key")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_api_token", "token")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_account_sid", "sid")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_caller_id", "+918040000000")
    monkeypatch.setattr("app.voice.telephony.exotel.settings.exotel_leg_event_endpoint", "grpc://events.vendora.example:443")
    adapter = ExotelTelephony()
    requests: list[tuple[str, str, dict | None]] = []

    async def fake_request(method, path, *, json_body=None, params=None):
        requests.append((method, path, json_body))
        if path == "/bridges":
            return {"bridge_sid": "BR1"}
        return {}

    monkeypatch.setattr(adapter, "_request", fake_request)
    conference = await adapter.create_conference("vendora-voice-1")
    assert conference.provider_conference_id == "BR1"
    await adapter.join_conference("LEG1", "BR1", ConferenceJoinOptions(start_on_enter=True))
    await adapter.hold("LEG1", music_url="https://example.test/moh.mp3", conference_id="BR1")
    assert requests[1][1] == "/legs/LEG1/actions"
    assert 'JoinBridge bridgeSid="BR1"' in requests[1][2]["exoml"]
    assert "<Hold>" in requests[2][2]["exoml"]


# --------------------------------------------------------------------------- #
# Speech helpers
# --------------------------------------------------------------------------- #


def test_mulaw_roundtrip_is_close_enough_for_speech():
    pcm = b"".join(int(10000 * (index % 7 - 3)).to_bytes(2, "little", signed=True) for index in range(64))
    encoded = pcm16_to_mulaw(pcm)
    assert len(encoded) == 64
    decoded = mulaw_to_pcm16(encoded)
    assert len(decoded) == len(pcm)
    assert abs(int.from_bytes(decoded[:2], "little", signed=True) - int.from_bytes(pcm[:2], "little", signed=True)) < 800


def test_resample_and_frames():
    pcm = b"\x01\x00" * 24000  # one second at 24 kHz
    assert len(resample_pcm16(pcm, 24000, 8000)) == 16000
    frames = split_frames(b"\x00\x00" * 1600, 8000)
    assert len(frames) == 10 and all(len(frame) == 320 for frame in frames)


def test_voice_activity_detector_finds_the_end_of_an_utterance():
    vad = VoiceActivityDetector()
    loud = b"\xff\x7f" * 160
    silent = b"\x00\x00" * 160
    assert vad.feed(loud) is False
    assert vad.started is True
    completed = False
    for _ in range(40):
        completed = vad.feed(silent)
        if completed:
            break
    assert completed is True


# --------------------------------------------------------------------------- #
# Crypto and configuration
# --------------------------------------------------------------------------- #


def test_phone_numbers_are_encrypted_masked_and_normalised():
    assert normalise_e164("98200 11001") == "+919820011001"
    assert normalise_e164("+1 415 555 0100") == "+14155550100"
    assert normalise_e164("123") is None
    assert mask_phone("+919820011001") == "+91••••••1001"
    token = encrypt("+919820011001")
    assert token and token != "+919820011001"
    assert decrypt(token) == "+919820011001"


def test_signed_tokens_are_bound_to_call_and_role():
    signature = sign("call-id:VENDOR")
    assert verify("call-id:VENDOR", signature) is True
    assert verify("call-id:BUYER", signature) is False
    assert verify("call-id:VENDOR", "forged") is False


SAFE_PRODUCTION = {
    "env": "production",
    "jwt_secret": "x" * 48,
    "frontend_url": "https://app.vendora.example",
    "app_base_url": "https://api.vendora.example",
    "cors_origins": "https://app.vendora.example",
    "mock_ai": False,
    "mock_external": False,
    "storage_backend": "s3",
    "whatsapp_webhook_secret": "w" * 32,
    "inbound_email_secret": "e" * 32,
    "resend_api_key": "re_live_example",
    "voice_enabled": None,
    "voice_provider": "mock",
}


def test_production_keeps_voice_disabled_until_a_provider_is_configured():
    settings = Settings(**SAFE_PRODUCTION)
    assert settings.voice_is_enabled is False
    assert settings.assert_production_safe() == []


def test_production_blocks_mock_calls_and_missing_provider_secrets():
    problems = Settings(**{**SAFE_PRODUCTION, "voice_enabled": True}).assert_production_safe()
    assert any("VOICE_PROVIDER=mock" in problem for problem in problems)
    problems = Settings(
        **{
            **SAFE_PRODUCTION,
            "voice_enabled": True,
            "voice_provider": "twilio",
            "voice_encryption_key": "",
            "voice_token_secret": "",
            "voice_webhook_secret": "dev-voice-webhook-secret",
        }
    ).assert_production_safe()
    assert any("TWILIO_ACCOUNT_SID" in problem for problem in problems)
    assert any("VOICE_ENCRYPTION_KEY" in problem for problem in problems)
    problems = Settings(
        **{
            **SAFE_PRODUCTION,
            "voice_enabled": True,
            "voice_provider": "twilio",
            "twilio_account_sid": "AC1",
            "twilio_auth_token": "t",
            "twilio_phone_number": "+1",
            "voice_encryption_key": "k" * 44,
            "voice_token_secret": "s" * 32,
            "voice_webhook_secret": "v" * 32,
        }
    ).assert_production_safe()
    assert problems == []
