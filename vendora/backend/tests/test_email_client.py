"""Brevo transactional-email integration tests."""

from __future__ import annotations

import base64

import pytest

from app.integrations import email_client


class FakeResponse:
    status_code = 201

    @staticmethod
    def json():
        return {"messageId": "<brevo-message-id>"}


class FakeAsyncClient:
    calls: list[dict] = []

    def __init__(self, *, timeout):
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, *, headers, json):
        self.calls.append({"url": url, "headers": headers, "json": json})
        return FakeResponse()


@pytest.mark.asyncio
async def test_brevo_api_is_preferred_over_smtp_and_maps_payload(monkeypatch):
    FakeAsyncClient.calls = []
    monkeypatch.setattr(email_client.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(email_client.settings, "mock_external", False)
    monkeypatch.setattr(email_client.settings, "resend_api_key", "")
    monkeypatch.setattr(email_client.settings, "brevo_api_key", "test-api-key")
    monkeypatch.setattr(email_client.settings, "smtp_host", "smtp-relay.brevo.com")
    monkeypatch.setattr(email_client.settings, "email_from", "Vendora <sender@example.com>")

    result = await email_client.send_email(
        to="Vendor <vendor@example.com>",
        subject="RFQ test",
        body_text="Please quote.",
        body_html="<p>Please quote.</p>",
        cc=["buyer@example.com"],
        attachments=[("spec.pdf", b"pdf-bytes", "application/pdf")],
    )

    assert result.ok is True
    assert result.provider == "brevo"
    assert result.reference == "<brevo-message-id>"
    call = FakeAsyncClient.calls[0]
    assert call["url"] == "https://api.brevo.com/v3/smtp/email"
    assert call["headers"]["api-key"] == "test-api-key"
    assert call["json"]["sender"] == {"name": "Vendora", "email": "sender@example.com"}
    assert call["json"]["to"] == [{"email": "vendor@example.com", "name": "Vendor"}]
    assert call["json"]["cc"] == [{"email": "buyer@example.com"}]
    assert call["json"]["htmlContent"] == "<p>Please quote.</p>"
    assert call["json"]["attachment"] == [
        {"name": "spec.pdf", "content": base64.b64encode(b"pdf-bytes").decode("ascii")}
    ]


@pytest.mark.asyncio
async def test_verify_provider_reports_brevo(monkeypatch):
    monkeypatch.setattr(email_client.settings, "mock_external", False)
    monkeypatch.setattr(email_client.settings, "resend_api_key", "")
    monkeypatch.setattr(email_client.settings, "brevo_api_key", "test-api-key")
    monkeypatch.setattr(email_client.settings, "smtp_host", "")

    assert await email_client.verify_provider() == {"provider": "brevo", "status": "configured"}
