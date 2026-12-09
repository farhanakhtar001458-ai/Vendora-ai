"""Tests for the AI assistant and AI phone-agent features.

Runs in mock-AI mode (the default test configuration): the assistant streams a
deterministic offline response and the call service generates deterministic
scripts/summaries — but through the *real* endpoints and the real backend
state machine, so the flows are exercised end to end.
"""

from __future__ import annotations

import json


class TestAssistant:
    async def test_chat_streams_response(self, client, buyer_headers):
        response = await client.post(
            "/api/v1/assistant/chat",
            headers=buyer_headers,
            json={"messages": [{"role": "user", "content": "Find vendors for MS angle"}]},
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = response.text
        assert "data: " in body
        done = json.loads(body.rsplit("data: ", 1)[-1].strip())
        assert done.get("done") is True

    async def test_chat_matches_multi_keyword_query(self, client, buyer_headers, demo_data):
        """A query with several terms must match vendors per-keyword, not as one phrase."""
        response = await client.post(
            "/api/v1/assistant/chat",
            headers=buyer_headers,
            json={"messages": [{"role": "user", "content": "show me steel hardware vendors"}]},
        )
        assert response.status_code == 200
        body = response.text
        done = json.loads(body.rsplit("data: ", 1)[-1].strip())
        assert done.get("done") is True
        assert done.get("matched_vendors", 0) >= 1

    async def test_chat_rejects_empty_messages(self, client, buyer_headers):
        response = await client.post(
            "/api/v1/assistant/chat",
            headers=buyer_headers,
            json={"messages": []},
        )
        assert response.status_code == 422

    async def test_compare_returns_structured_result(self, client, buyer_headers, demo_data, vendor_ids):
        ids = vendor_ids[:2]
        response = await client.post(
            "/api/v1/assistant/compare",
            headers=buyer_headers,
            json={"vendor_ids": ids},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["ok"] is True
        comparison = payload["comparison"]
        assert "summary" in comparison
        assert len(comparison["table"]) == 2

    async def test_compare_requires_two_vendors(self, client, buyer_headers, vendor_ids):
        response = await client.post(
            "/api/v1/assistant/compare",
            headers=buyer_headers,
            json={"vendor_ids": [vendor_ids[0]]},
        )
        assert response.status_code == 422


class TestAiCalls:
    async def test_full_call_lifecycle(self, client, buyer_headers, demo_data, vendor_ids):
        # 1. Start a call — generates the AI script.
        start = await client.post(
            "/api/v1/calls/start",
            headers=buyer_headers,
            json={"vendor_id": vendor_ids[0]},
        )
        assert start.status_code == 201, start.text
        call = start.json()
        call_id = call["id"]
        assert call["status"] in {"ACTIVE", "RINGING", "QUEUED"}
        assert call["script"]

        # 2. Stream real transcript segments.
        for speaker, content in [
            ("VENDOR", "Our price is 120 per kg with 18% GST."),
            ("AI", "Thank you — could you confirm delivery in 7 days?"),
        ]:
            seg = await client.post(
                f"/api/v1/calls/{call_id}/transcript",
                headers=buyer_headers,
                json={"speaker": speaker, "content": content},
            )
            assert seg.status_code == 200
            assert seg.json()["ok"] is True

        # 3. Complete — generates the AI summary + extracted quotation.
        completed = await client.post(
            f"/api/v1/calls/{call_id}/complete",
            headers=buyer_headers,
        )
        assert completed.status_code == 200, completed.text
        final = completed.json()
        assert final["status"] == "COMPLETED"
        assert final["summary"]
        assert "negotiation_status" in final

        # 4. Detail includes the transcript.
        detail = await client.get(f"/api/v1/calls/{call_id}", headers=buyer_headers)
        assert detail.status_code == 200
        assert len(detail.json()["transcripts"]) == 2

    async def test_call_history_lists_sessions(self, client, buyer_headers, vendor_ids):
        start = await client.post(
            "/api/v1/calls/start",
            headers=buyer_headers,
            json={"vendor_id": vendor_ids[0]},
        )
        assert start.status_code == 201
        listing = await client.get("/api/v1/calls", headers=buyer_headers)
        assert listing.status_code == 200
        assert listing.json()["total"] >= 1

    async def test_provider_status_endpoint(self, client, buyer_headers):
        response = await client.get("/api/v1/calls/provider", headers=buyer_headers)
        assert response.status_code == 200
        payload = response.json()
        assert payload["ok"] is True
        assert "provider" in payload

    async def test_cancel_call(self, client, buyer_headers, vendor_ids):
        start = await client.post(
            "/api/v1/calls/start",
            headers=buyer_headers,
            json={"vendor_id": vendor_ids[0]},
        )
        call_id = start.json()["id"]
        cancelled = await client.post(f"/api/v1/calls/{call_id}/cancel", headers=buyer_headers)
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELLED"

    async def test_call_requires_auth(self, client, vendor_ids):
        response = await client.post(
            "/api/v1/calls/start",
            json={"vendor_id": vendor_ids[0]},
        )
        assert response.status_code == 401
