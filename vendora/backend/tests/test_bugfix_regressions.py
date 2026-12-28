"""Regression tests covering schema validation, audit logging, negotiation math,
PDF XML escaping, webhook intake edge cases, seeder scoring, and PO lifecycle."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.ai.mock_payloads import SAMPLES, customise_reply
from app.ai.negotiation_agent import _money
from app.enums import DispatchChannel
from app.integrations.webhook_router import _match_and_ingest
from app.models import Organization, PurchaseOrder, Quote, Rfq, Vendor
from app.pdf.po_generator import generate_po_pdf
from app.schemas.vendor import VendorCreate


class TestSchemaAndOrgValidation:
    async def test_login_updates_last_login_at_and_org_nullable_fields_can_be_cleared(
        self, client: AsyncClient, admin_headers: dict[str, str]
    ) -> None:
        me = (await client.get("/api/v1/auth/me", headers=admin_headers)).json()
        assert me["user"]["last_login_at"] is not None

        set_resp = await client.patch(
            "/api/v1/org",
            headers=admin_headers,
            json={"gstin": "27AABCN1234F1Z5", "address": "Plot 42, Pune"},
        )
        assert set_resp.status_code == 200, set_resp.text
        assert set_resp.json()["gstin"] == "27AABCN1234F1Z5"

        clear_resp = await client.patch(
            "/api/v1/org",
            headers=admin_headers,
            json={"gstin": None, "address": None},
        )
        assert clear_resp.status_code == 200, clear_resp.text
        assert clear_resp.json()["gstin"] is None
        assert clear_resp.json()["address"] is None

        # Restore original demo org values so other tests stay isolated.
        await client.patch(
            "/api/v1/org",
            headers=admin_headers,
            json={
                "gstin": "27AABCN1234F1Z5",
                "address": "Plot 42, MIDC Bhosari, Pune, Maharashtra 411026",
            },
        )

    async def test_invite_user_enforces_password_strength(
        self, client: AsyncClient, admin_headers: dict[str, str]
    ) -> None:
        weak = await client.post(
            "/api/v1/org/users",
            headers=admin_headers,
            json={
                "email": f"weak-{uuid.uuid4().hex[:6]}@northforge.example",
                "full_name": "Weak Pass",
                "role": "BUYER",
                "password": "alllowercasepassword",
            },
        )
        assert weak.status_code in {400, 422}

    def test_whatsapp_formatted_number_normalises_before_max_length(self) -> None:
        vendor = VendorCreate(
            company_name="Formatted Phone Co",
            whatsapp_number="  +91 (98201) - 12345 - 67  ",
            gstin="27aaecs4419b1z2",
        )
        assert vendor.whatsapp_number == "+91982011234567"
        assert vendor.gstin == "27AAECS4419B1Z2"

    async def test_vendor_update_blocks_duplicate_company_name(
        self, client: AsyncClient, buyer_headers: dict[str, str]
    ) -> None:
        v1 = (
            await client.post(
                "/api/v1/vendors",
                headers=buyer_headers,
                json={"company_name": f"DupCheck Alpha {uuid.uuid4().hex[:6]}", "email": "a@dup.example"},
            )
        ).json()
        v2 = (
            await client.post(
                "/api/v1/vendors",
                headers=buyer_headers,
                json={"company_name": f"DupCheck Beta {uuid.uuid4().hex[:6]}", "email": "b@dup.example"},
            )
        ).json()

        conflict = await client.patch(
            f"/api/v1/vendors/{v2['id']}",
            headers=buyer_headers,
            json={"company_name": v1["company_name"]},
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "VENDOR_EXISTS"


class TestAuditAndLifecycleFixes:
    async def test_seeded_quotes_have_persisted_ai_scores(
        self, client: AsyncClient, buyer_headers: dict[str, str]
    ) -> None:
        rfqs = (await client.get("/api/v1/rfqs", headers=buyer_headers)).json()["items"]
        evaluating = next(r for r in rfqs if r["quote_count"] >= 2)
        detail = (await client.get(f"/api/v1/rfqs/{evaluating['id']}", headers=buyer_headers)).json()
        scores = [q["ai_score"] for q in detail["quotes"]]
        assert any(s and s > 0 for s in scores), f"Expected non-zero seeded ai_score, got {scores}"

    async def test_rfq_update_logs_audit_and_dispatch_logs_once(
        self, client: AsyncClient, buyer_headers: dict[str, str], vendor_ids: list[str]
    ) -> None:
        created = (
            await client.post(
                "/api/v1/rfqs",
                headers=buyer_headers,
                json={
                    "title": f"Audit Check RFQ {uuid.uuid4().hex[:6]}",
                    "item_name": "SS 304 Sheet",
                    "quantity": 50,
                    "unit": "SHEET",
                    "deadline": (date.today() + timedelta(days=15)).isoformat(),
                    "vendor_ids": vendor_ids[:2],
                    "channels": "EMAIL",
                    "dispatch_now": False,
                },
            )
        ).json()

        bad_patch = await client.patch(
            f"/api/v1/rfqs/{created['id']}",
            headers=buyer_headers,
            json={"deadline": (date.today() - timedelta(days=2)).isoformat()},
        )
        assert bad_patch.status_code in {400, 422}
        assert bad_patch.json()["code"] in {"DEADLINE_IN_PAST", "VALIDATION_ERROR"}

        ok_patch = await client.patch(
            f"/api/v1/rfqs/{created['id']}",
            headers=buyer_headers,
            json={"title": "Audit Check RFQ Updated"},
        )
        assert ok_patch.status_code == 200

        dispatched = await client.post(
            f"/api/v1/rfqs/{created['id']}/dispatch",
            headers=buyer_headers,
            json={"vendor_ids": vendor_ids[:2], "channels": "EMAIL"},
        )
        assert dispatched.status_code == 200

        logs = (
            await client.get(
                "/api/v1/audit-logs",
                headers=buyer_headers,
                params={"entity_type": "rfq", "entity_id": created["id"]},
            )
        ).json()["items"]
        actions = [entry["action"] for entry in logs]
        assert actions.count("RFQ_UPDATED") == 1
        assert actions.count("RFQ_DISPATCHED") == 1

    async def test_quote_zero_delivery_days_and_vendor_hydration_on_get_and_status(
        self, client: AsyncClient, buyer_headers: dict[str, str], rfq_payload: dict, vendor_ids: list[str]
    ) -> None:
        rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
        created_quote = await client.post(
            f"/api/v1/rfqs/{rfq['id']}/quotes",
            headers=buyer_headers,
            json={
                "vendor_id": vendor_ids[0],
                "unit_price": 82.5,
                "freight_cost": 0,
                "gst_percent": 18,
                "credit_days": 30,
                "delivery_days": 0,
            },
        )
        assert created_quote.status_code == 201, created_quote.text
        qid = created_quote.json()["id"]

        fetched = (await client.get(f"/api/v1/quotes/{qid}", headers=buyer_headers)).json()
        assert fetched["delivery_days"] == 0
        assert fetched["vendor_name"] != "Unknown vendor"

        updated = (
            await client.patch(
                f"/api/v1/quotes/{qid}/status",
                headers=buyer_headers,
                json={"status": "SHORTLISTED"},
            )
        ).json()
        assert updated["status"] == "SHORTLISTED"
        assert updated["vendor_name"] == fetched["vendor_name"]

    async def test_parsed_quote_preserves_zero_delivery_days(
        self, client: AsyncClient, buyer_headers: dict[str, str], rfq_payload: dict, vendor_ids: list[str]
    ) -> None:
        rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
        response = await client.post(
            "/api/v1/quotes/ingest-text",
            headers=buyer_headers,
            json={
                "rfq_id": rfq["id"],
                "vendor_id": vendor_ids[0],
                "raw_text": "Rate Rs 80/kg, freight 100, GST 18%, delivery 0 days, credit 30 days.",
                "source_channel": "WHATSAPP",
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["delivery_days"] == 0

    async def test_po_cancel_resets_quote_and_blocks_cancelling_issued_po(
        self,
        client: AsyncClient,
        buyer_headers: dict[str, str],
        approver_headers: dict[str, str],
        rfq_payload: dict,
        vendor_ids: list[str],
    ) -> None:
        rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
        q1 = (
            await client.post(
                f"/api/v1/rfqs/{rfq['id']}/quotes",
                headers=buyer_headers,
                json={
                    "vendor_id": vendor_ids[0],
                    "unit_price": 80,
                    "freight_cost": 1000,
                    "gst_percent": 18,
                    "credit_days": 30,
                    "delivery_days": 7,
                },
            )
        ).json()
        q2 = (
            await client.post(
                f"/api/v1/rfqs/{rfq['id']}/quotes",
                headers=buyer_headers,
                json={
                    "vendor_id": vendor_ids[1],
                    "unit_price": 85,
                    "freight_cost": 1200,
                    "gst_percent": 18,
                    "credit_days": 30,
                    "delivery_days": 10,
                },
            )
        ).json()

        po = (
            await client.post(
                "/api/v1/purchase-orders",
                headers=buyer_headers,
                json={"rfq_id": rfq["id"], "quote_id": q1["id"]},
            )
        ).json()
        assert po["status"] == "PENDING_APPROVAL"

        cancelled = await client.post(
            f"/api/v1/purchase-orders/{po['id']}/cancel",
            headers=approver_headers,
            json={"reason": "Switch supplier"},
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "CANCELLED"

        q1_after = (await client.get(f"/api/v1/quotes/{q1['id']}", headers=buyer_headers)).json()
        assert q1_after["status"] == "PARSED"
        rfq_after = (await client.get(f"/api/v1/rfqs/{rfq['id']}", headers=buyer_headers)).json()
        assert rfq_after["rfq"]["status"] == "UNDER_REVIEW"

        # Approve (which also issues) a replacement PO on q2 and ensure ISSUED POs cannot be cancelled.
        po2 = (
            await client.post(
                "/api/v1/purchase-orders",
                headers=buyer_headers,
                json={"rfq_id": rfq["id"], "quote_id": q2["id"]},
            )
        ).json()
        approved = await client.post(
            f"/api/v1/purchase-orders/{po2['id']}/approve",
            headers=approver_headers,
            json={"confirm": True},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "ISSUED"

        cannot_cancel = await client.post(
            f"/api/v1/purchase-orders/{po2['id']}/cancel",
            headers=approver_headers,
            json={"reason": "Too late"},
        )
        assert cannot_cancel.status_code == 409
        assert cannot_cancel.json()["code"] == "PO_ALREADY_ISSUED"


class TestNegotiationPdfAndWebhooks:
    def test_money_formatting_and_mock_reply_rendering(self) -> None:
        assert _money(Decimal("84.5")) == "84.50"
        assert _money(Decimal("125000.5")) == "1,25,000.50"
        assert _money(Decimal("125000")) == "1,25,000"

        hinglish_sample = next(s for s in SAMPLES if s.key == "steel-messy")
        custom = customise_reply(hinglish_sample, vendor_name="Deccan Steel", signature="test-seed")
        assert f"{int(custom.freight_cost)}" in custom.text
        assert f"{custom.delivery_days} din" in custom.text
        assert f"{custom.credit_days} din" in custom.text

    async def test_negotiation_uses_pre_tax_benchmark_and_hydrates_vendor_name(
        self, client: AsyncClient, buyer_headers: dict[str, str], rfq_payload: dict, vendor_ids: list[str]
    ) -> None:
        rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
        await client.post(
            f"/api/v1/rfqs/{rfq['id']}/quotes",
            headers=buyer_headers,
            json={
                "vendor_id": vendor_ids[0],
                "unit_price": 80,
                "freight_cost": 1000,
                "gst_percent": 18,
                "credit_days": 45,
                "delivery_days": 7,
            },
        )
        await client.post(
            f"/api/v1/rfqs/{rfq['id']}/quotes",
            headers=buyer_headers,
            json={
                "vendor_id": vendor_ids[1],
                "unit_price": 90,
                "freight_cost": 2000,
                "gst_percent": 18,
                "credit_days": 15,
                "delivery_days": 12,
            },
        )

        drafts_resp = await client.post(
            f"/api/v1/rfqs/{rfq['id']}/negotiations/draft",
            headers=buyer_headers,
            json={"tone": "ENGLISH", "top_n": 2},
        )
        assert drafts_resp.status_code == 200, drafts_resp.text
        drafts = drafts_resp.json()["drafts"]
        assert len(drafts) == 2
        for draft in drafts:
            assert draft["vendor_name"] != "Vendor"
            assert draft["target_price"] is not None
        # With pre-tax benchmark = 80.00/unit on a 90.00/unit quote, ratio=0.888 -> 5% discount -> 85.50
        # (previously GST-inflated benchmark ~95.58 gave ratio > 1 -> 3% discount -> 87.30).
        expensive_draft = max(drafts, key=lambda d: d["target_price"])
        assert expensive_draft["target_price"] == 85.50

    async def test_po_pdf_escapes_xml_special_characters(self) -> None:
        org = Organization(
            id=uuid.uuid4(),
            name="R&D <Steel & Sons> Pvt Ltd",
            gstin="27AABCN1234F1Z5",
            address="Plot #42 & 43, <Sector 7>, Pune",
            approval_threshold_amount=Decimal("200000"),
            currency="INR",
        )
        vendor = Vendor(
            id=uuid.uuid4(),
            org_id=org.id,
            company_name="M/s Shah & Co <Metals>",
            contact_name="Kiran & Team",
            email="sales@shah.example",
            gstin="27AAECS4419B1Z2",
        )
        rfq = Rfq(
            id=uuid.uuid4(),
            org_id=org.id,
            rfq_code="VND-RFQ-2026-0777",
            title="Plates <IS 2062> & Angles",
            item_name="MS Plate 10mm <Grade A & B>",
            quantity=Decimal("100"),
            unit="KG",
            specs="Cut <100x200> & deburr; C&F Pune",
            deadline=date.today() + timedelta(days=14),
        )
        quote = Quote(
            id=uuid.uuid4(),
            rfq_id=rfq.id,
            vendor_id=vendor.id,
            org_id=org.id,
            unit_price=Decimal("85.00"),
            quantity=Decimal("100"),
            freight_cost=Decimal("500.00"),
            gst_percent=Decimal("18.00"),
            total_landed_cost=Decimal("10620.00"),
            credit_days=30,
            delivery_days=7,
        )
        po = PurchaseOrder(
            id=uuid.uuid4(),
            po_number="VND-PO-2026-0777",
            rfq_id=rfq.id,
            winning_quote_id=quote.id,
            vendor_id=vendor.id,
            org_id=org.id,
            total_amount=Decimal("10620.00"),
        )
        pdf_bytes, filename = await generate_po_pdf(
            po=po, organization=org, rfq=rfq, vendor=vendor, quote=quote, approver_name="Aarav & <Co>"
        )
        assert pdf_bytes.startswith(b"%PDF-")
        assert filename.endswith(".pdf")

    @pytest.mark.usefixtures("demo_data")
    async def test_webhook_rejects_malformed_org_hint_and_matches_whatsapp_phone_without_code(
        self, client: AsyncClient, buyer_headers: dict[str, str], vendor_ids: list[str]
    ) -> None:
        bad_hint = await client.post(
            "/webhooks/email?org_id=not-a-valid-uuid",
            headers={"X-Inbound-Secret": "test-inbound-secret"},
            json={
                "from": "unknown@nowhere.example",
                "subject": "Quote",
                "text": "Rate Rs 80/kg",
            },
        )
        assert bad_hint.status_code == 202
        assert bad_hint.json()["matched"] is False

        vendor = (await client.get(f"/api/v1/vendors/{vendor_ids[0]}", headers=buyer_headers)).json()
        assert vendor["whatsapp_number"]
        rfq = (
            await client.post(
                "/api/v1/rfqs",
                headers=buyer_headers,
                json={
                    "title": f"WA Fallback {uuid.uuid4().hex[:6]}",
                    "item_name": "HR Coil",
                    "quantity": 200,
                    "unit": "KG",
                    "deadline": (date.today() + timedelta(days=20)).isoformat(),
                    "vendor_ids": [vendor["id"]],
                    "channels": "WHATSAPP",
                    "dispatch_now": True,
                },
            )
        ).json()

        result = await _match_and_ingest(
            channel=DispatchChannel.WHATSAPP,
            payload={
                "from": vendor["whatsapp_number"].lstrip("+"),
                "subject": "",
                "text": "Sir rate 79/kg, freight 1500, GST 18%, delivery 6 days, credit 30 days.",
                "attachments": [],
                "rfq_code": None,
            },
        )
        assert result["matched"] is True, result
        assert result["rfq_code"] == rfq["rfq_code"]
        assert result["quote_id"] is not None
