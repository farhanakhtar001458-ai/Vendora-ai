"""Cross-tenant isolation: Org B must never read or mutate Org A's data."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.security


async def test_other_org_cannot_read_vendor(client, buyer_headers, other_org_headers, demo_data):
    vendor_id = str(next(iter(demo_data["vendors"].values())).id)
    own = await client.get(f"/api/v1/vendors/{vendor_id}", headers=buyer_headers)
    assert own.status_code == 200

    foreign = await client.get(f"/api/v1/vendors/{vendor_id}", headers=other_org_headers)
    assert foreign.status_code == 404  # 404, not 403 — never leak existence


async def test_other_org_cannot_read_or_edit_rfq(client, buyer_headers, other_org_headers, rfq_payload):
    created = await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)
    assert created.status_code == 201, created.text
    rfq_id = created.json()["id"]

    assert (await client.get(f"/api/v1/rfqs/{rfq_id}", headers=other_org_headers)).status_code == 404
    assert (
        await client.get(f"/api/v1/rfqs/{rfq_id}/comparison", headers=other_org_headers)
    ).status_code == 404
    assert (await client.get(f"/api/v1/rfqs/{rfq_id}/quotes", headers=other_org_headers)).status_code == 404
    patched = await client.patch(
        f"/api/v1/rfqs/{rfq_id}", headers=other_org_headers, json={"title": "Hijacked title"}
    )
    assert patched.status_code == 404

    cancelled = await client.post(f"/api/v1/rfqs/{rfq_id}/cancel", headers=other_org_headers, json={})
    assert cancelled.status_code == 404

    # The owner still sees an unchanged, untouched RFQ.
    current = await client.get(f"/api/v1/rfqs/{rfq_id}", headers=buyer_headers)
    assert current.json()["rfq"]["title"] == rfq_payload["title"]


async def test_other_org_cannot_use_foreign_vendor_in_rfq(client, other_org_headers, demo_data, vendor_ids):
    response = await client.post(
        "/api/v1/rfqs",
        headers=other_org_headers,
        json={
            "title": "Cross tenant attempt",
            "item_name": "Steel",
            "quantity": 10,
            "unit": "KG",
            "deadline": "2099-01-01",
            "vendor_ids": vendor_ids[:1],
            "dispatch_now": False,
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_VENDOR"


async def test_lists_are_scoped_to_the_tenant(client, buyer_headers, other_org_headers):
    mine = await client.get("/api/v1/vendors", headers=buyer_headers)
    theirs = await client.get("/api/v1/vendors", headers=other_org_headers)
    assert mine.json()["total"] >= 8
    assert theirs.json()["total"] == 0
    assert theirs.json()["items"] == []

    audit_mine = await client.get("/api/v1/audit-logs", headers=buyer_headers)
    audit_theirs = await client.get("/api/v1/audit-logs", headers=other_org_headers)
    assert audit_mine.json()["total"] > 0
    for entry in audit_theirs.json()["items"]:
        assert entry["org_id"] != mine.json()["items"][0]["org_id"]


async def test_other_org_cannot_touch_purchase_orders(
    client, buyer_headers, approver_headers, other_org_headers, rfq_payload
):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    vendor_id = rfq_payload["vendor_ids"][0]
    quote = await client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes",
        headers=buyer_headers,
        json={
            "vendor_id": vendor_id,
            "unit_price": 60,
            "gst_percent": 18,
            "freight_cost": 500,
            "credit_days": 15,
            "delivery_days": 6,
        },
    )
    assert quote.status_code == 201, quote.text
    po = await client.post(
        "/api/v1/purchase-orders",
        headers=buyer_headers,
        json={"rfq_id": rfq["id"], "quote_id": quote.json()["id"]},
    )
    assert po.status_code == 201, po.text
    po_id = po.json()["id"]

    assert (
        await client.get(f"/api/v1/purchase-orders/{po_id}", headers=other_org_headers)
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/purchase-orders/{po_id}/approve", headers=other_org_headers, json={"confirm": True}
        )
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/purchase-orders/{po_id}/pdf", headers=other_org_headers)
    ).status_code == 404

    # the rightful approver can still issue it
    approved = await client.post(
        f"/api/v1/purchase-orders/{po_id}/approve", headers=approver_headers, json={"confirm": True}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "ISSUED"


async def test_simulator_cannot_inject_into_other_tenant(
    client, buyer_headers, other_org_headers, rfq_payload
):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    response = await client.post(
        "/api/v1/dev/simulate-vendor-reply",
        headers=other_org_headers,
        json={"rfq_id": rfq["id"]},
    )
    assert response.status_code == 404
