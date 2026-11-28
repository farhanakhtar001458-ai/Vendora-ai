"""Authentication, session rotation and role-based access control."""

from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.security


async def test_register_creates_org_and_admin(client):
    suffix = uuid.uuid4().hex[:8]
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "org_name": f"Acme Trading {suffix}",
            "full_name": "Acme Admin",
            "email": f"admin-{suffix}@acme.example",
            "password": "StrongPass123",
            "gstin": "27AABCN1234F1Z5",
            "approval_threshold_amount": 150000,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["role"] == "ADMIN"
    assert body["organization"]["name"] == f"Acme Trading {suffix}"
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0

    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["organization"]["approval_threshold_amount"] == 150000.0


async def test_duplicate_email_is_rejected(client, demo_data):
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "org_name": "Duplicate Org",
            "full_name": "Dup Admin",
            "email": "admin@northforge.example",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == "EMAIL_TAKEN"


async def test_login_failures_are_generic(client, demo_data):
    wrong_password = await client.post(
        "/api/v1/auth/login", json={"email": "buyer@northforge.example", "password": "nope12345"}
    )
    assert wrong_password.status_code == 401
    assert wrong_password.json()["code"] == "INVALID_CREDENTIALS"
    unknown = await client.post(
        "/api/v1/auth/login", json={"email": "ghost@northforge.example", "password": "nope12345"}
    )
    assert unknown.status_code == 401
    assert unknown.json()["detail"] == wrong_password.json()["detail"]  # no user enumeration


async def test_refresh_rotates_and_validates_type(client, demo_data):
    session = await client.post(
        "/api/v1/auth/login", json={"email": "buyer@northforge.example", "password": "Vendora@2026"}
    )
    tokens = session.json()
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != tokens["access_token"]

    wrong_type = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert wrong_type.status_code == 401
    assert wrong_type.json()["code"] == "INVALID_REFRESH_TOKEN"


async def test_buyer_cannot_manage_team(client, buyer_headers):
    response = await client.post(
        "/api/v1/org/users",
        headers=buyer_headers,
        json={"email": "new@northforge.example", "full_name": "New User", "role": "BUYER"},
    )
    assert response.status_code == 403


async def test_admin_can_invite_and_deactivate(client, admin_headers):
    email = f"invited-{uuid.uuid4().hex[:6]}@northforge.example"
    invited = await client.post(
        "/api/v1/org/users",
        headers=admin_headers,
        json={"email": email, "full_name": "Invited Approver", "role": "APPROVER"},
    )
    assert invited.status_code == 201, invited.text
    body = invited.json()
    assert body["temporary_password"]
    assert body["role"] == "APPROVER"

    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": body["temporary_password"]}
    )
    assert login.status_code == 200

    deactivated = await client.delete(f"/api/v1/org/users/{body['id']}", headers=admin_headers)
    assert deactivated.status_code == 200

    blocked = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": body["temporary_password"]}
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "USER_INACTIVE"


async def test_approver_cannot_manage_vendors(client, approver_headers):
    response = await client.post(
        "/api/v1/vendors",
        headers=approver_headers,
        json={"company_name": "Should Not Exist Ltd", "category": "Raw Material"},
    )
    assert response.status_code == 403


async def test_unauthenticated_requests_are_401(client):
    for path in ("/api/v1/rfqs", "/api/v1/vendors", "/api/v1/dashboard/summary", "/api/v1/audit-logs"):
        response = await client.get(path)
        assert response.status_code == 401, path
        assert response.json()["code"] == "UNAUTHENTICATED"
