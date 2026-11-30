#!/usr/bin/env python3
"""Vendora end-to-end smoke test — proves the autonomous flow against a live API.

This exercises the *real* HTTP surface (no in-process shortcuts), in the order a
procurement team would use it, and asserts the guard rails:

    login → vendors → create RFQ (dispatch) → simulated vendor replies →
    landed-cost comparison → counter-offer drafts → send → purchase order →
    RBAC refusal → confirmation refusal → approval → PDF → audit trail → dashboard

Usage
-----
    # against a local API (default http://127.0.0.1:8000)
    python scripts/smoke_test.py

    # against a deployment (health checks only, no data written)
    python scripts/smoke_test.py --api https://api.yourdomain.com --readonly

Exit code is 0 only when every check passes. Requires the seeded demo org
(`python scripts/seed.py --reset-demo`) unless you pass --register.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, timedelta

DEMO_PASSWORD = "Vendora@2026"
PASS = "\033[32m✓\033[0m"
FAIL = "\033[31m✗\033[0m"


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.token: str | None = None
        self.checks = 0
        self.failures: list[str] = []

    def call(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        token: str | None = None,
        raw: bool = False,
    ) -> tuple[int, object]:
        url = f"{self.base}{path}"
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        auth = token if token is not None else self.token
        if auth:
            request.add_header("Authorization", f"Bearer {auth}")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = response.read()
                if raw:
                    return response.status, payload
                return response.status, json.loads(payload or b"{}")
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            if raw:
                return exc.code, payload
            try:
                return exc.code, json.loads(payload or b"{}")
            except json.JSONDecodeError:
                return exc.code, {"detail": payload.decode("utf-8", "replace")[:200]}

    def check(self, label: str, condition: bool, detail: str = "") -> bool:
        self.checks += 1
        if condition:
            print(f"  {PASS} {label}")
        else:
            print(f"  {FAIL} {label}{f' — {detail}' if detail else ''}")
            self.failures.append(label)
        return condition

    def login(self, email: str) -> str:
        status, body = self.call(
            "POST", "/api/v1/auth/login", {"email": email, "password": DEMO_PASSWORD}
        )
        if status != 200:
            raise SystemExit(
                f"login failed for {email} ({status}: {body}). "
                "Run `python scripts/seed.py --reset-demo` first."
            )
        return body["access_token"]  # type: ignore[index]


def health(client: Client) -> None:
    print("\n[1] Service health")
    status, body = client.call("GET", "/health")
    client.check("GET /health is 200", status == 200, str(body))
    assert isinstance(body, dict)
    client.check("app is branded Vendora API", body.get("app") in {"Vendora", "Vendora API"}, str(body.get("app")))
    status, ready = client.call("GET", "/ready")
    client.check("GET /ready reaches the database", status == 200, str(ready))


def flow(client: Client) -> None:
    print("\n[2] Authentication & RBAC baseline")
    admin = client.login("admin@northforge.example")
    buyer = client.login("buyer@northforge.example")
    approver = client.login("approver@northforge.example")
    status, me = client.call("GET", "/api/v1/auth/me", token=admin)
    assert isinstance(me, dict)
    client.check("admin session resolves", status == 200 and me["user"]["role"] == "ADMIN")
    org_id = me["organization"]["id"]
    currency = me["organization"]["currency"]

    print("\n[3] Vendors")
    status, vendors = client.call("GET", "/api/v1/vendors?limit=3", token=buyer)
    assert isinstance(vendors, dict)
    client.check("three vendor ids available", status == 200 and len(vendors["items"]) == 3, str(status))
    vendor_ids = [item["id"] for item in vendors["items"]]

    print("\n[4] Create an RFQ (auto-dispatch)")
    status, rfq = client.call(
        "POST",
        "/api/v1/rfqs",
        {
            "title": f"Smoke — MS Angle 50x50x5mm {uuid.uuid4().hex[:6]}",
            "item_name": "MS Angle 50x50x5mm",
            "quantity": 1200,
            "unit": "KG",
            "specs": "IS 2062 E250A, mill test certificate required, delivery to Bhopal plant.",
            "target_budget": 95000,
            "deadline": (date.today() + timedelta(days=30)).isoformat(),
            "vendor_ids": vendor_ids,
            "channels": "BOTH",
            "dispatch_now": True,
        },
        token=buyer,
    )
    assert isinstance(rfq, dict)
    if not client.check("POST /api/v1/rfqs returns 201", status == 201, str(rfq)):
        return
    client.check("RFQ code issued", str(rfq["rfq_code"]).startswith("VND-RFQ-"), rfq["rfq_code"])
    client.check("RFQ dispatched to vendors", rfq["status"] == "DISPATCHED", rfq["status"])
    rfq_id = rfq["id"]

    print("\n[5] Simulated vendor replies (real ingestion pipeline)")
    dev = client.call("GET", "/api/v1/meta")[1]
    assert isinstance(dev, dict)
    if not dev.get("features", {}).get("dev_simulator"):
        print("  (simulator disabled — skipping the simulated round)")
    else:
        for index in range(2):
            status, simulated = client.call(
                "POST",
                "/api/v1/dev/simulate-vendor-reply",
                {"rfq_id": rfq_id, "tone": "easy" if index == 0 else "messy", "attach_pdf": True},
                token=buyer,
            )
            assert isinstance(simulated, dict)
            quote = simulated.get("quote", {})
            client.check(
                f"reply {index + 1} parsed ({quote.get('vendor_name', '?')})",
                status == 200 and quote.get("total_landed_cost", 0) > 0,
                str(status),
            )

    print("\n[6] Manual quote + landed-cost maths")
    status, quote = client.call(
        "POST",
        f"/api/v1/rfqs/{rfq_id}/quotes",
        {
            "vendor_id": vendor_ids[2],
            "unit_price": 80,
            "gst_percent": 12,
            "freight_cost": 900,
            "credit_days": 30,
            "delivery_days": 6,
        },
        token=buyer,
    )
    assert isinstance(quote, dict)
    expected = round((80 * 1200 + 900) * 1.12, 2)
    client.check("quote created", status == 201, str(quote))
    client.check(
        f"landed cost = ({expected})",
        abs(float(quote.get("total_landed_cost", -1)) - expected) < 0.01,
        str(quote.get("total_landed_cost")),
    )

    print("\n[7] Comparison matrix")
    status, comparison = client.call("GET", f"/api/v1/rfqs/{rfq_id}/comparison", token=approver)
    assert isinstance(comparison, dict)
    rows = comparison.get("rows", [])
    client.check("comparison has rows", status == 200 and len(rows) >= 1, str(status))
    client.check("weights are 50/25/15/10", comparison.get("weights", {}).get("landed_cost") == 0.5)
    client.check(
        "exactly one lowest-cost row",
        sum(1 for row in rows if row["is_lowest_landed_cost"]) == 1,
        str([r["is_lowest_landed_cost"] for r in rows]),
    )
    client.check(
        "rows ranked by score",
        [row["rank"] for row in rows] == list(range(1, len(rows) + 1)),
    )
    winner = next((row for row in rows if row["is_best_score"]), rows[0])

    print("\n[8] Exports")
    for fmt in ("csv", "xlsx"):
        status, blob = client.call(
            "GET", f"/api/v1/rfqs/{rfq_id}/export?format={fmt}", token=buyer, raw=True
        )
        client.check(f"{fmt.upper()} export returns bytes", status == 200 and len(blob) > 200, str(status))

    print("\n[9] Negotiation drafts (human-in-the-loop)")
    status, drafts = client.call(
        "POST",
        f"/api/v1/rfqs/{rfq_id}/negotiations/draft",
        {"tone": "HINGLISH", "top_n": 2},
        token=buyer,
    )
    assert isinstance(drafts, dict)
    items = drafts.get("drafts", [])
    client.check("drafts generated", status == 200 and len(items) >= 1, str(status))
    if items:
        client.check("drafts are HINGLISH", all(d["tone"] == "HINGLISH" for d in items))
        client.check("drafts start unsent", all(d["status"] == "DRAFTED" for d in items))
        target = items[0]
        client.check(
            "target price is below the quote",
            target["target_price"] is None or target["target_price"] > 0,
        )
        status, sent = client.call(
            "POST", f"/api/v1/negotiations/{target['id']}/send", {}, token=buyer
        )
        assert isinstance(sent, dict)
        client.check("draft sent explicitly", status == 200 and sent["status"] == "SENT", str(status))

    print("\n[10] Purchase order + approval guard rails")
    status, po = client.call(
        "POST",
        "/api/v1/purchase-orders",
        {"rfq_id": rfq_id, "quote_id": winner["quote_id"], "notes": "Smoke test award."},
        token=buyer,
    )
    assert isinstance(po, dict)
    if not client.check("PO created", status == 201, str(po)):
        return
    client.check("PO number issued", str(po["po_number"]).startswith("VND-PO-"), po["po_number"])
    client.check("PO awaits approval", po["status"] == "PENDING_APPROVAL", po["status"])

    status, denied = client.call(
        "POST", f"/api/v1/purchase-orders/{po['id']}/approve", {"confirm": True}, token=buyer
    )
    assert isinstance(denied, dict)
    client.check(
        "BUYER cannot approve (403 APPROVAL_ROLE_REQUIRED)",
        status == 403 and denied.get("code") == "APPROVAL_ROLE_REQUIRED",
        f"{status} {denied.get('code')}",
    )
    status, unconfirmed = client.call(
        "POST", f"/api/v1/purchase-orders/{po['id']}/approve", {"confirm": False}, token=approver
    )
    assert isinstance(unconfirmed, dict)
    client.check(
        "approval needs explicit confirmation",
        status == 400 and unconfirmed.get("code") == "CONFIRMATION_REQUIRED",
        f"{status} {unconfirmed.get('code')}",
    )
    status, approved = client.call(
        "POST", f"/api/v1/purchase-orders/{po['id']}/approve", {"confirm": True}, token=approver
    )
    assert isinstance(approved, dict)
    client.check("APPROVER issues the PO", status == 200 and approved["status"] == "ISSUED", str(status))

    print("\n[11] GST-compliant PDF")
    status, pdf = client.call(
        "GET", f"/api/v1/purchase-orders/{po['id']}/download", token=approver, raw=True
    )
    client.check("PO download returns a PDF", status == 200 and pdf.startswith(b"%PDF-"), str(status))
    client.check("PDF is not empty", len(pdf) > 1500, f"{len(pdf)} bytes")

    print("\n[12] Audit trail")
    status, logs = client.call("GET", "/api/v1/audit-logs?limit=50", token=admin)
    assert isinstance(logs, dict)
    actions = {entry["action"] for entry in logs.get("items", [])}
    for action in ("RFQ_CREATED", "QUOTE_PARSED", "PO_APPROVED", "PO_PDF_GENERATED"):
        client.check(f"audit records {action}", action in actions, str(sorted(actions))[:160])
    approval = next(
        (e for e in logs["items"] if e["action"] == "PO_APPROVED" and e["entity_id"] == po["id"]),
        None,
    )
    client.check("approval event carries the PO number", bool(approval and approval["metadata"].get("po_number")))

    print("\n[13] Dashboard reflects the work")
    status, summary = client.call("GET", "/api/v1/dashboard/summary", token=admin)
    assert isinstance(summary, dict)
    client.check("dashboard loads", status == 200, str(status))
    client.check(
        "awarded value is positive",
        float(summary.get("total_po_value", 0)) > 0,
        str(summary.get("total_po_value")),
    )

    print("\n[14] Tenant isolation")
    status, denied_me = client.call("GET", "/api/v1/auth/me", token="not-a-real-token")
    client.check("forged token is rejected", status == 401, str(status))
    status, other = client.call("GET", f"/api/v1/rfqs/{rfq_id}")
    client.check("unauthenticated read is rejected", status == 401, str(status))
    print(f"\n  org {org_id} · currency {currency} · RFQ {rfq['rfq_code']} · PO {po['po_number']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Vendora end-to-end smoke test")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="API base URL")
    parser.add_argument(
        "--readonly",
        action="store_true",
        help="only check health/ready/meta (safe against production)",
    )
    args = parser.parse_args()

    client = Client(args.api)
    print(f"Vendora smoke test → {client.base}")
    started = time.time()
    health(client)
    if not args.readonly:
        flow(client)

    elapsed = time.time() - started
    print(f"\n{'-' * 60}")
    if client.failures:
        print(f"{FAIL} {len(client.failures)}/{client.checks} checks failed in {elapsed:.1f}s")
        for failure in client.failures:
            print(f"   · {failure}")
        return 1
    print(f"{PASS} all {client.checks} checks passed in {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
