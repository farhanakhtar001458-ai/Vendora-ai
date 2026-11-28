"""The full autonomous procurement lifecycle, end to end."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e


async def test_full_lifecycle_create_dispatch_parse_score_negotiate_approve(
    client, buyer_headers, approver_headers, rfq_payload
):
    # 1. Create + dispatch an RFQ -------------------------------------------
    created = await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)
    assert created.status_code == 201, created.text
    rfq = created.json()
    assert rfq["rfq_code"].startswith("VND-RFQ-")
    assert rfq["status"] in {"DISPATCHED", "COLLECTING_QUOTES"}
    assert rfq["vendor_count"] == len(rfq_payload["vendor_ids"])

    detail = (await client.get(f"/api/v1/rfqs/{rfq['id']}", headers=buyer_headers)).json()
    assert len(detail["vendors"]) == len(rfq_payload["vendor_ids"])
    assert all(v["dispatch_status"] in {"SENT", "FAILED"} for v in detail["vendors"])

    # 2. Inbound quotes through the dev simulator (real AI path) ------------
    for tone in ("easy", "messy"):
        simulated = await client.post(
            "/api/v1/dev/simulate-vendor-reply",
            headers=buyer_headers,
            json={"rfq_id": rfq["id"], "tone": tone},
        )
        assert simulated.status_code == 200, simulated.text
        quote = simulated.json()["quote"]
        assert quote["total_landed_cost"] > 0
        assert 0 <= quote["confidence_score"] <= 1
        assert quote["vendor_name"]

    # 3. Manual quote (server-side landed cost) ----------------------------
    manual = await client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes",
        headers=buyer_headers,
        json={
            "vendor_id": rfq_payload["vendor_ids"][2],
            "unit_price": 80,
            "gst_percent": 12,
            "freight_cost": 900,
            "credit_days": 21,
            "delivery_days": 18,
        },
    )
    assert manual.status_code == 201, manual.text
    expected = (80 * rfq_payload["quantity"] + 900) * 1.12
    assert abs(manual.json()["total_landed_cost"] - expected) < 0.02
    assert isinstance(manual.json()["anomalies"], list)

    # 4. Comparison matrix -------------------------------------------------
    comparison = (await client.get(f"/api/v1/rfqs/{rfq['id']}/comparison", headers=buyer_headers)).json()
    assert len(comparison["rows"]) == 3
    ranks = [row["rank"] for row in comparison["rows"]]
    assert ranks == sorted(ranks)
    assert sum(1 for row in comparison["rows"] if row["is_lowest_landed_cost"]) == 1
    assert sum(1 for row in comparison["rows"] if row["is_best_score"]) == 1
    cheapest = min(comparison["rows"], key=lambda r: r["total_landed_cost"])
    assert cheapest["is_lowest_landed_cost"]
    assert comparison["potential_savings"] > 0
    assert comparison["weights"]["landed_cost"] == 0.5

    # 5. Exports -----------------------------------------------------------
    csv_export = await client.get(f"/api/v1/rfqs/{rfq['id']}/export?format=csv", headers=buyer_headers)
    assert csv_export.status_code == 200
    assert b"Total landed cost" in csv_export.content
    xlsx_export = await client.get(f"/api/v1/rfqs/{rfq['id']}/export?format=xlsx", headers=buyer_headers)
    assert xlsx_export.status_code == 200
    assert xlsx_export.content[:2] == b"PK"

    # 6. Counter-offer drafts (human-in-the-loop) --------------------------
    drafts = await client.post(
        f"/api/v1/rfqs/{rfq['id']}/negotiations/draft",
        headers=buyer_headers,
        json={"tone": "ENGLISH", "top_n": 2},
    )
    assert drafts.status_code == 200, drafts.text
    draft_list = drafts.json()["drafts"]
    assert 1 <= len(draft_list) <= 2
    vendor_names = {row["vendor_name"] for row in comparison["rows"]}
    for draft in draft_list:
        assert draft["status"] == "DRAFTED"
        assert draft["target_price"] and draft["target_price"] > 0
        # no competitor names leaked into the message
        for name in vendor_names - {draft["vendor_name"]}:
            assert name not in draft["message_body"]
        assert "48 hour" in draft["message_body"].lower() or "48 ghante" in draft["message_body"].lower()

    sent = await client.post(
        f"/api/v1/negotiations/{draft_list[0]['id']}/send", headers=buyer_headers, json={}
    )
    assert sent.status_code == 200
    assert sent.json()["status"] == "SENT"
    resent = await client.post(
        f"/api/v1/negotiations/{draft_list[0]['id']}/send", headers=buyer_headers, json={}
    )
    assert resent.status_code == 409

    # 7. Purchase order + approval threshold gate --------------------------
    winner = comparison["rows"][0]
    po = await client.post(
        "/api/v1/purchase-orders",
        headers=buyer_headers,
        json={"rfq_id": rfq["id"], "quote_id": winner["quote_id"]},
    )
    assert po.status_code == 201, po.text
    po_body = po.json()
    assert po_body["po_number"].startswith("VND-PO-")
    assert po_body["status"] == "PENDING_APPROVAL"

    double_po = await client.post(
        "/api/v1/purchase-orders",
        headers=buyer_headers,
        json={"rfq_id": rfq["id"], "quote_id": winner["quote_id"]},
    )
    assert double_po.status_code == 409

    buyer_approval = await client.post(
        f"/api/v1/purchase-orders/{po_body['id']}/approve", headers=buyer_headers, json={"confirm": True}
    )
    assert buyer_approval.status_code == 403
    assert buyer_approval.json()["code"] == "APPROVAL_ROLE_REQUIRED"

    unconfirmed = await client.post(
        f"/api/v1/purchase-orders/{po_body['id']}/approve", headers=approver_headers, json={"confirm": False}
    )
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["code"] == "CONFIRMATION_REQUIRED"

    approved = await client.post(
        f"/api/v1/purchase-orders/{po_body['id']}/approve", headers=approver_headers, json={"confirm": True}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "ISSUED"
    assert approved.json()["has_pdf"] is True
    assert approved.json()["approved_by_name"]

    # 8. PO PDF ------------------------------------------------------------
    pdf = await client.get(f"/api/v1/purchase-orders/{po_body['id']}/download", headers=approver_headers)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 2000

    link = await client.get(f"/api/v1/purchase-orders/{po_body['id']}/pdf", headers=buyer_headers)
    assert link.status_code == 200
    assert link.json()["download_url"].startswith("http")
    assert link.json()["filename"].endswith(".pdf")

    # 9. Audit trail -------------------------------------------------------
    audit = (await client.get("/api/v1/audit-logs?limit=100", headers=buyer_headers)).json()
    actions = {entry["action"] for entry in audit["items"]}
    for expected_action in {
        "RFQ_CREATED",
        "RFQ_DISPATCHED",
        "QUOTE_PARSED",
        "NEGOTIATION_DRAFTED",
        "NEGOTIATION_SENT",
        "PO_CREATED",
        "PO_APPROVED",
        "PO_PDF_GENERATED",
    }:
        assert expected_action in actions, expected_action

    rfq_audit = (
        await client.get(
            f"/api/v1/audit-logs?entity_type=purchase_order&entity_id={po_body['id']}", headers=buyer_headers
        )
    ).json()
    approval_entry = next(e for e in rfq_audit["items"] if e["action"] == "PO_APPROVED")
    assert approval_entry["metadata"]["po_number"] == po_body["po_number"]

    # 10. RFQ + dashboard end state ---------------------------------------
    final_rfq = (await client.get(f"/api/v1/rfqs/{rfq['id']}", headers=buyer_headers)).json()
    assert final_rfq["rfq"]["status"] == "PO_ISSUED"

    dashboard = (await client.get("/api/v1/dashboard/summary", headers=buyer_headers)).json()
    assert dashboard["total_po_value"] >= winner["total_landed_cost"]
    assert dashboard["approved_po_count"] >= 1
    assert dashboard["pending_approvals"] == 0
    assert dashboard["savings_amount"] > 0


async def test_approval_threshold_is_recorded_for_escalation(
    client, admin_headers, approver_headers, buyer_headers, rfq_payload
):
    """A PO above the org threshold still needs APPROVER/ADMIN, and is flagged."""
    org = (await client.get("/api/v1/org", headers=admin_headers)).json()
    patched = await client.patch("/api/v1/org", headers=admin_headers, json={"approval_threshold_amount": 1})
    assert patched.status_code == 200
    try:
        await _assert_escalation_flow(client, buyer_headers, approver_headers, admin_headers, rfq_payload)
    finally:
        restored = await client.patch(
            "/api/v1/org",
            headers=admin_headers,
            json={"approval_threshold_amount": org["approval_threshold_amount"]},
        )
        assert restored.status_code == 200


async def _assert_escalation_flow(client, buyer_headers, approver_headers, admin_headers, rfq_payload):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    quote = await client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes",
        headers=buyer_headers,
        json={
            "vendor_id": rfq_payload["vendor_ids"][0],
            "unit_price": 95,
            "gst_percent": 18,
            "freight_cost": 2000,
            "credit_days": 10,
            "delivery_days": 5,
        },
    )
    po = (
        await client.post(
            "/api/v1/purchase-orders",
            headers=buyer_headers,
            json={"rfq_id": rfq["id"], "quote_id": quote.json()["id"]},
        )
    ).json()

    blocked = await client.post(
        f"/api/v1/purchase-orders/{po['id']}/approve", headers=buyer_headers, json={"confirm": True}
    )
    assert blocked.status_code == 403

    approved = await client.post(
        f"/api/v1/purchase-orders/{po['id']}/approve", headers=approver_headers, json={"confirm": True}
    )
    assert approved.status_code == 200

    logs = (await client.get("/api/v1/audit-logs?action=PO_APPROVED&limit=20", headers=admin_headers)).json()
    entry = next(e for e in logs["items"] if e["entity_id"] == po["id"])
    assert entry["metadata"]["threshold_escalation"] is True
    assert entry["metadata"]["approval_threshold"] == 1.0


async def test_purchase_order_detail_is_fully_typed(
    client, buyer_headers, approver_headers, admin_headers, rfq_payload
):
    """The detail payload feeds the PO screen — every field it renders must exist."""
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    quote_payload = {
        "vendor_id": rfq_payload["vendor_ids"][-1],
        "unit_price": 80,
        "gst_percent": 12,
        "freight_cost": 900,
        "credit_days": 30,
        "delivery_days": 6,
    }
    quote = (
        await client.post(f"/api/v1/rfqs/{rfq['id']}/quotes", headers=buyer_headers, json=quote_payload)
    ).json()
    po = (
        await client.post(
            "/api/v1/purchase-orders",
            headers=buyer_headers,
            json={"rfq_id": rfq["id"], "quote_id": quote["id"], "notes": "typed detail"},
        )
    ).json()

    response = await client.get(f"/api/v1/purchase-orders/{po['id']}", headers=approver_headers)
    assert response.status_code == 200
    detail = response.json()

    # The quote inherits the RFQ quantity (it is authoritative, never inferred).
    quantity = rfq_payload["quantity"]
    subtotal = 80 * quantity
    gst_amount = round((subtotal + 900) * 0.12, 2)

    assert set(detail) == {"po", "quote", "vendor", "rfq"}
    assert detail["quote"]["subtotal"] == subtotal
    assert detail["quote"]["gst_amount"] == gst_amount
    assert detail["quote"]["total_landed_cost"] == round(subtotal + 900 + gst_amount, 2)
    assert detail["vendor"]["company_name"]
    assert "category" in detail["vendor"]
    assert detail["rfq"]["rfq_code"] == rfq["rfq_code"]
    assert detail["rfq"]["quantity"] == float(quantity)
    # no `notes` leak: the API contract for PurchaseOrderOut does not expose it
    assert "notes" not in detail["po"]
