"""Uploads, storage safety, PO PDF generation and webhook ingestion."""

from __future__ import annotations

import hashlib
import hmac
import io
import json

import pytest
from pypdf import PdfReader

from app.config import settings
from app.pdf.inr_words import inr_grouped, inr_words
from app.storage import storage_service


def _quotation_pdf(
    text: str = "Rate 72.50 per KG, GST 18%, freight 1800, 15 days credit, delivery 7 days",
) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    doc.build(
        [
            Paragraph("Quotation - Shreeji Metals Pvt Ltd", styles["Title"]),
            Spacer(1, 12),
            Paragraph(text, styles["BodyText"]),
        ]
    )
    return buffer.getvalue()


def test_upload_validation_matrix():
    pdf = _quotation_pdf()
    name, mime = storage_service.validate_upload("My Quote.PDF", pdf, "application/pdf")
    assert name == "My_Quote.PDF" and mime == "application/pdf"

    cases = [
        ("empty.pdf", b"", "application/pdf", "EMPTY_FILE"),
        ("huge.pdf", b"%PDF-1.4" + b"0" * (11 * 1024 * 1024), "application/pdf", "FILE_TOO_LARGE"),
        ("malware.exe", b"MZ\x90", "application/octet-stream", "UNSUPPORTED_FILE_TYPE"),
        ("spoof.png", pdf, "image/png", "UNSUPPORTED_FILE_TYPE"),
        ("wrong.csv", b"\x00\x01\x02binary", "text/csv", "UNSUPPORTED_FILE_TYPE"),
    ]
    for filename, content, mime, expected in cases:
        with pytest.raises(storage_service.StorageError) as error:
            storage_service.validate_upload(filename, content, mime)
        assert error.value.code == expected, filename


def test_filename_sanitisation_and_key_layout():
    name, _ = storage_service.validate_upload("../../etc/pass wd.pdf", _quotation_pdf(), "application/pdf")
    assert "/" not in name and ".." not in name and " " not in name

    key = storage_service.build_key(
        org_id="11111111-1111-1111-1111-111111111111", prefix="quotes", filename="quote.pdf"
    )
    assert key.startswith("org/11111111-1111-1111-1111-111111111111/quotes/")
    assert key.endswith("quote.pdf")


def test_path_traversal_is_rejected():
    for bad in ("../etc/passwd", "/etc/passwd", "org/a/../../b.pdf", "org//x.pdf"):
        with pytest.raises(storage_service.StorageError):
            storage_service.local_file_path(bad)


@pytest.mark.asyncio
async def test_signed_url_roundtrip_and_tamper_detection():
    key = await storage_service.upload_file(
        org_id="22222222-2222-2222-2222-222222222222",
        key_prefix="quotes",
        filename="signed.pdf",
        content=_quotation_pdf(),
        content_type="application/pdf",
    )
    assert await storage_service.read_file(key)
    url = await storage_service.get_download_url(key, filename="signed.pdf")
    from urllib.parse import parse_qs, urlparse

    query = parse_qs(urlparse(url).query)
    expires, signature = query["expires"][0], query["sig"][0]
    assert storage_service.verify_local_url(key, expires, signature)
    assert not storage_service.verify_local_url(key, expires, "0" * 64)
    assert not storage_service.verify_local_url("org/other/file.pdf", expires, signature)


@pytest.mark.asyncio
async def test_purchase_order_pdf_is_gst_compliant(client, buyer_headers, approver_headers, rfq_payload):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    quote = await client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes",
        headers=buyer_headers,
        json={
            "vendor_id": rfq_payload["vendor_ids"][0],
            "unit_price": 72.5,
            "gst_percent": 18,
            "freight_cost": 1800,
            "credit_days": 15,
            "delivery_days": 7,
        },
    )
    po = (
        await client.post(
            "/api/v1/purchase-orders",
            headers=buyer_headers,
            json={"rfq_id": rfq["id"], "quote_id": quote.json()["id"]},
        )
    ).json()
    approved = await client.post(
        f"/api/v1/purchase-orders/{po['id']}/approve", headers=approver_headers, json={"confirm": True}
    )
    assert approved.status_code == 200, approved.text

    pdf = await client.get(f"/api/v1/purchase-orders/{po['id']}/download", headers=buyer_headers)
    assert pdf.content[:5] == b"%PDF-"
    reader = PdfReader(io.BytesIO(pdf.content))
    assert len(reader.pages) >= 1
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    for expected in (
        po["po_number"],
        "27AABCN1234F1Z5",
        "CGST",
        "SGST",
        "Generated via Vendora",
        "Northforge Industries",
    ):
        assert expected in text, expected


def test_inr_words_and_grouping():
    assert inr_words(145000) == "One Lakh Forty Five Thousand Rupees Only"
    assert inr_words(1256000) == "Twelve Lakh Fifty Six Thousand Rupees Only"
    assert inr_words(25000000) == "Two Crore Fifty Lakh Rupees Only"
    assert inr_words("1234.50") == "One Thousand Two Hundred Thirty Four Rupees and Fifty Paise Only"
    assert inr_grouped(1450000) == "14,50,000.00"
    assert inr_grouped("104784.4") == "1,04,784.40"


@pytest.mark.asyncio
async def test_whatsapp_webhook_signature_enforced(client, monkeypatch, rfq_payload, buyer_headers):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    vendor = (
        await client.get(f"/api/v1/vendors/{rfq_payload['vendor_ids'][0]}", headers=buyer_headers)
    ).json()
    body = json.dumps(
        {
            "from": vendor["whatsapp_number"],
            "text": f"{rfq['rfq_code']} rate 70 per kg GST 18% freight 1500 credit 20 days delivery 8 days",
        }
    ).encode()

    monkeypatch.setattr(settings, "mock_external", False)
    unsigned = await client.post(
        "/webhooks/whatsapp", content=body, headers={"content-type": "application/json"}
    )
    assert unsigned.status_code == 401
    assert unsigned.json()["code"] == "INVALID_SIGNATURE"

    signature = (
        "sha256=" + hmac.new(settings.whatsapp_webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    )
    signed = await client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"content-type": "application/json", "X-Hub-Signature-256": signature},
    )
    assert signed.status_code in {200, 202}, signed.text

    tampered = await client.post(
        "/webhooks/whatsapp",
        content=body + b" ",
        headers={"content-type": "application/json", "X-Hub-Signature-256": signature},
    )
    assert tampered.status_code == 401
    monkeypatch.setattr(settings, "mock_external", True)


@pytest.mark.asyncio
async def test_email_webhook_ingests_a_matched_quote(client, buyer_headers, rfq_payload):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    vendor = (
        await client.get(f"/api/v1/vendors/{rfq_payload['vendor_ids'][1]}", headers=buyer_headers)
    ).json()
    payload = {
        "from": vendor["email"],
        "subject": f"Re: {rfq['rfq_code']} quotation",
        "text": "Please find our best offer: rate 68.50 per KG, GST 18%, freight 2400, 30 days credit, delivery 9 days.",
        "attachments": [],
    }
    response = await client.post(
        "/webhooks/email",
        json=payload,
        headers={
            "X-Vendora-Signature": "sha256="
            + hmac.new(
                settings.inbound_email_secret.encode(), json.dumps(payload).encode(), hashlib.sha256
            ).hexdigest()
        },
    )
    # mock_external=true accepts any/absent signature by design; the quote must land.
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["rfq_code"] == rfq["rfq_code"]
    assert body["quote_id"]

    quotes = (await client.get(f"/api/v1/rfqs/{rfq['id']}/quotes", headers=buyer_headers)).json()
    assert quotes["total"] == 1
    assert quotes["items"][0]["vendor_id"] == vendor["id"]


@pytest.mark.asyncio
async def test_webhook_ignores_unmatched_senders(client, buyer_headers, rfq_payload):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    response = await client.post(
        "/webhooks/email",
        json={
            "from": "spam@random.example",
            "subject": f"Re: {rfq['rfq_code']}",
            "text": "hello",
            "attachments": [],
        },
    )
    assert response.status_code == 202
    assert response.json()["matched"] is False


@pytest.mark.asyncio
async def test_upload_endpoint_parses_pdf_quote(client, buyer_headers, rfq_payload):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    pdf = _quotation_pdf()
    response = await client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes/upload",
        headers=buyer_headers,
        data={"vendor_id": rfq_payload["vendor_ids"][0]},
        files={"file": ("quotation.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    quote = response.json()
    assert quote["has_file"] is True
    assert quote["unit_price"] == 72.5
    assert quote["gst_percent"] == 18
    assert quote["status"] == "PARSED"

    link = await client.get(f"/api/v1/quotes/{quote['id']}/file", headers=buyer_headers)
    assert link.status_code == 200
    assert link.json()["download_url"].startswith("http")


@pytest.mark.asyncio
async def test_upload_endpoint_rejects_bad_files(client, buyer_headers, rfq_payload):
    rfq = (await client.post("/api/v1/rfqs", headers=buyer_headers, json=rfq_payload)).json()
    response = await client.post(
        f"/api/v1/rfqs/{rfq['id']}/quotes/upload",
        headers=buyer_headers,
        data={"vendor_id": rfq_payload["vendor_ids"][0]},
        files={"file": ("payload.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_FILE_TYPE"
