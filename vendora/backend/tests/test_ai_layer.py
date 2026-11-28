"""AI parser + negotiation engine behaviour in deterministic mock mode."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.ai import mock_payloads
from app.ai.negotiation_agent import draft_counter_offer, redact_competitor_names
from app.ai.quote_parser import ParsedQuote, evaluate_anomalies, parse_quote
from app.enums import Tone


class Rfq:
    rfq_code = "VND-RFQ-2026-0001"
    item_name = "MS Angle 50x50x5mm"
    quantity = Decimal("1200")
    unit = "KG"
    deadline = date.today() + timedelta(days=12)
    target_budget = Decimal("98000")


class Vendor:
    company_name = "Deccan Steel Traders"
    contact_name = "Farhan Qureshi"


class FakeQuote:
    unit_price = Decimal("68.90")
    gst_percent = Decimal("18")
    freight_cost = Decimal("4600")
    credit_days = 30
    delivery_days = 11
    quantity = Decimal("1200")


class Org:
    name = "Northforge Industries"


@pytest.mark.asyncio
@pytest.mark.unit
async def test_parse_plain_text_and_numbers():
    parsed = await parse_quote(
        raw_text="Rate: Rs. 72.50 per KG, GST 18%, freight 1,800, 15 days credit, delivery 7 days, valid 21 days",
        rfq=Rfq(),
        vendor=Vendor(),
    )
    assert parsed.unit_price == Decimal("72.50")
    assert parsed.gst_percent == Decimal("18")
    assert parsed.freight_cost == Decimal("1800")
    assert parsed.credit_days == 15
    assert parsed.delivery_days == 7
    assert parsed.validity_date is not None
    assert 0.5 <= float(parsed.confidence_score) <= 1.0
    assert parsed.used_mock is True


@pytest.mark.asyncio
@pytest.mark.unit
async def test_parse_messy_hinglish_never_raises():
    sample = mock_payloads.sample_by_key("steel-messy").text
    parsed = await parse_quote(raw_text=sample, rfq=Rfq(), vendor=Vendor())
    assert parsed.unit_price == Decimal("68.90")
    assert parsed.credit_days == 30
    assert parsed.delivery_days == 11
    assert 0 < float(parsed.confidence_score) <= 1
    assert parsed.anomalies  # lead time / freight flags


@pytest.mark.asyncio
@pytest.mark.unit
async def test_parse_spreadsheet_and_pdf_documents():
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Item", "Qty", "Unit", "Rate", "GST %", "Freight", "Credit days", "Delivery days"])
    sheet.append(["5-Ply Carton", 8000, "NOS", 46.20, 18, 7500, 45, 14])
    buffer = __import__("io").BytesIO()
    workbook.save(buffer)

    class CartonRfq(Rfq):
        item_name = "5-Ply Printed Export Carton"
        quantity = Decimal("8000")
        unit = "NOS"
        deadline = date.today() + timedelta(days=30)
        target_budget = Decimal("420000")

    parsed = await parse_quote(
        file_bytes=buffer.getvalue(),
        filename="quote.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        rfq=CartonRfq(),
        vendor=Vendor(),
    )
    assert parsed.unit_price == Decimal("46.2")
    assert parsed.credit_days == 45
    assert parsed.confidence_score >= Decimal("0.8")


@pytest.mark.unit
def test_anomaly_codes_cover_all_paths():
    base = {"unit_price": Decimal("50"), "quantity": Decimal("1200")}

    def codes(parsed: dict) -> set[str]:
        return {a["code"] for a in evaluate_anomalies(parsed={**base, **parsed}, rfq=Rfq())}

    assert "MISSING_GST" in codes({"gst_percent": None, "freight_cost": 0, "delivery_days": 2})
    assert "HIGH_FREIGHT" in codes({"gst_percent": 18, "freight_cost": 30000, "delivery_days": 2})
    assert "DELIVERY_PAST_DEADLINE" in codes({"gst_percent": 18, "freight_cost": 0, "delivery_days": 40})
    assert "LEAD_TIME_TIGHT" in codes({"gst_percent": 18, "freight_cost": 0, "delivery_days": 10})
    assert "OVER_TARGET_BUDGET" in codes(
        {"unit_price": Decimal("120"), "gst_percent": 18, "freight_cost": 0, "delivery_days": 2}
    )
    assert "UNIT_MISMATCH" in codes({"gst_percent": 18, "freight_cost": 0, "delivery_days": 2, "unit": "NOS"})
    assert "MISSING_FIELD" in evaluate_anomalies(parsed={"unit_price": None}, rfq=Rfq())[0]["code"]


@pytest.mark.asyncio
@pytest.mark.unit
@pytest.mark.parametrize("tone", [Tone.ENGLISH, Tone.HINGLISH])
async def test_counter_offer_is_polite_cheaper_and_leak_free(tone):
    message = await draft_counter_offer(
        rfq=Rfq(),
        quote=FakeQuote(),
        vendor=Vendor(),
        organization=Org(),
        tone=tone,
        benchmark_landed_cost=Decimal("68.90"),
        other_vendor_names=["Shreeji Metals Pvt Ltd", "Bharat Alloys & Co"],
    )
    assert message.tone == tone.value
    assert message.target_price < Decimal("68.90")
    assert message.target_price >= Decimal("68.90") * Decimal("0.88")
    assert "₹" in message.body
    assert len(message.subject) <= 90
    assert "Shreeji" not in message.body and "Bharat" not in message.body


@pytest.mark.unit
def test_redact_competitor_names_strips_identity_and_stats():
    body = "Shreeji Metals quoted lower. We have 4 quotes; the lowest bid is 68. Competing offers differ."
    cleaned = redact_competitor_names(body, ["Shreeji Metals Pvt Ltd"])
    for needle in ("Shreeji", "4 quotes", "lowest bid", "Competing"):
        assert needle not in cleaned


@pytest.mark.asyncio
@pytest.mark.unit
async def test_mock_mode_uses_no_network(monkeypatch):
    import httpx

    calls: list[int] = []

    async def forbidden(*args, **kwargs):
        calls.append(1)
        raise AssertionError("network call attempted in MOCK_AI mode")

    monkeypatch.setattr(httpx.AsyncClient, "send", forbidden)
    await parse_quote(
        raw_text="rate 10 per kg gst 18% freight 100 credit 30 delivery 5", rfq=Rfq(), vendor=Vendor()
    )
    await draft_counter_offer(rfq=Rfq(), quote=FakeQuote(), vendor=Vendor(), organization=Org())
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.unit
async def test_unreadable_document_degrades_gracefully():
    parsed = await parse_quote(
        file_bytes=b"not a real pdf",
        filename="broken.pdf",
        content_type="application/pdf",
        rfq=Rfq(),
        vendor=Vendor(),
    )
    assert isinstance(parsed, ParsedQuote)
    assert parsed.unit_price is None
    assert parsed.confidence_score <= Decimal("0.2")
    assert parsed.anomalies[0]["code"] == "MISSING_FIELD"
