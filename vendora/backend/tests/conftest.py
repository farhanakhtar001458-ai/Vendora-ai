"""Pytest fixtures: isolated test database, seeded tenant, async HTTP client.

The schema is created by running the *real* Alembic migrations, so the test-suite
also guards against migration drift. Every external provider runs in mock mode
(`MOCK_AI`, `MOCK_EXTERNAL`, `STORAGE_BACKEND=local`).
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:@/vendora_test?host=/tmp/pgdata"
)
os.environ.update(
    {
        "ENV": "test",
        "DATABASE_URL": TEST_DB_URL,
        "MOCK_AI": "true",
        "MOCK_EXTERNAL": "true",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": tempfile.mkdtemp(prefix="vendora-test-storage-"),
        "JWT_SECRET": "test-only-secret-not-used-in-production-0123456789",
        "RATE_LIMIT_PER_MINUTE": "10000",
        "INBOUND_EMAIL_SECRET": "test-inbound-secret",
        "WHATSAPP_WEBHOOK_SECRET": "test-whatsapp-secret",
        "PW_HASH": "bcrypt",
    }
)

BACKEND_DIR = Path(__file__).resolve().parent.parent

from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Organization, User  # noqa: E402
from app.seeder import seed_database  # noqa: E402


def _run_migrations() -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_DB_URL)
    command.upgrade(config, "head")


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Drop and recreate the test schema from the Alembic migrations."""
    import asyncpg  # local import: only needed for provisioning

    async def provision() -> None:
        conn = await asyncpg.connect(host="/tmp/pgdata", user="postgres", database="postgres")
        try:
            exists = await conn.fetchval(
                "select 1 from pg_database where datname = 'vendora_test'"
            )
            if not exists:
                await conn.execute("create database vendora_test")
        finally:
            await conn.close()

    asyncio.run(provision())

    from sqlalchemy import text

    async def drop_schema() -> None:
        from app.db import dispose_engine

        async with engine.begin() as connection:
            await connection.execute(text("DROP SCHEMA public CASCADE"))
            await connection.execute(text("CREATE SCHEMA public"))
        # The engine's pooled connections belong to this short-lived loop:
        # dispose them so the session loop gets fresh ones.
        await dispose_engine()

    asyncio.run(drop_schema())
    _run_migrations()


@pytest.fixture(scope="session", autouse=True)
async def demo_data(migrated_database: None) -> AsyncIterator[dict]:
    """Seed the demo tenant once for the whole session."""
    async with SessionLocal() as session:
        result = await seed_database(session)
    yield result


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


@pytest.fixture
async def db_session():
    async with SessionLocal() as session:
        yield session


async def _login(client: AsyncClient, email: str, password: str = "Vendora@2026") -> dict:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
async def admin_headers(client: AsyncClient, demo_data: dict) -> dict[str, str]:
    session = await _login(client, "admin@northforge.example")
    return {"Authorization": f"Bearer {session['access_token']}"}


@pytest.fixture
async def buyer_headers(client: AsyncClient, demo_data: dict) -> dict[str, str]:
    session = await _login(client, "buyer@northforge.example")
    return {"Authorization": f"Bearer {session['access_token']}"}


@pytest.fixture
async def approver_headers(client: AsyncClient, demo_data: dict) -> dict[str, str]:
    session = await _login(client, "approver@northforge.example")
    return {"Authorization": f"Bearer {session['access_token']}"}


@pytest.fixture
async def other_org_headers(client: AsyncClient) -> dict[str, str]:
    """A second, completely separate tenant used for isolation tests."""
    suffix = uuid.uuid4().hex[:8]
    payload = {
        "org_name": f"Isolation Test Org {suffix}",
        "full_name": "Isolation Admin",
        "email": f"admin-{suffix}@isolation.example",
        "password": "Secret123",
    }
    response = await client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    yield {"Authorization": f"Bearer {token}", "org_id": response.json()["organization"]["id"]}
    # cleanup
    async with SessionLocal() as session:
        from sqlalchemy import delete

        org = await session.get(Organization, uuid.UUID(response.json()["organization"]["id"]))
        if org is not None:
            await session.execute(delete(User).where(User.org_id == org.id))
            await session.execute(delete(Organization).where(Organization.id == org.id))
            await session.commit()


@pytest.fixture
def vendor_ids(demo_data: dict) -> list[str]:
    return [str(vendor.id) for vendor in demo_data["vendors"].values()]


@pytest.fixture
async def rfq_payload(vendor_ids: list[str]) -> dict:
    return {
        "title": f"Pytest RFQ {uuid.uuid4().hex[:6]}",
        "item_name": "MS Angle 50x50x5mm",
        "quantity": 1000,
        "unit": "KG",
        "specs": "IS 2062 E250A, hot rolled, MTC required",
        "target_budget": 90000,
        "deadline": "2099-12-31",
        "vendor_ids": vendor_ids[:3],
        "channels": "BOTH",
        "dispatch_now": True,
    }
