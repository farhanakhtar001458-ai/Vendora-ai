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
from urllib.parse import parse_qs, urlparse

import pytest

_TEST_TMP_DIR = Path(tempfile.mkdtemp(prefix="vendora-test-"))


def _resolve_test_db_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    pg_socket = Path("/tmp/pgdata/.s.PGSQL.5432")
    if pg_socket.exists():
        return "postgresql+asyncpg://postgres:@/vendora_test?host=/tmp/pgdata"
    return f"sqlite+aiosqlite:///{_TEST_TMP_DIR / 'vendora_test.db'}"


TEST_DB_URL = _resolve_test_db_url()
os.environ.update(
    {
        "ENV": "test",
        "DATABASE_URL": TEST_DB_URL,
        "MOCK_AI": "true",
        "MOCK_EXTERNAL": "true",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": str(_TEST_TMP_DIR / "storage"),
        "JWT_SECRET": "test-only-secret-not-used-in-production-0123456789",
        "RATE_LIMIT_PER_MINUTE": "10000",
        "INBOUND_EMAIL_SECRET": "test-inbound-secret",
        "WHATSAPP_WEBHOOK_SECRET": "test-whatsapp-secret",
        "PW_HASH": "bcrypt",
        # Voice procurement: mock telephony only, never a real call; calling window always open.
        "VOICE_PROVIDER": "mock",
        "VOICE_WORKER_ENABLED": "false",
        "VOICE_STT_PROVIDER": "mock",
        "VOICE_TTS_PROVIDER": "mock",
        "VOICE_RECORDING_ENABLED": "true",
        "VOICE_CALLING_WINDOW_START": "0",
        "VOICE_CALLING_WINDOW_END": "24",
        "VOICE_WEBHOOK_SECRET": "test-voice-webhook-secret-0123456789",
        "VOICE_TOKEN_SECRET": "test-voice-token-secret-0123456789",
        "VOICE_ENCRYPTION_KEY": "dGVzdC1vbmx5LXZvaWNlLWtleS0wMTIzNDU2Nzg5MDEyMzQ1Njc4OQ==",
    }
)

BACKEND_DIR = Path(__file__).resolve().parent.parent

from httpx import ASGITransport, AsyncClient  # noqa: E402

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


def _provision_postgres(dsn: str) -> None:
    import asyncpg  # local import: only needed for PostgreSQL provisioning

    parsed = urlparse(dsn.replace("postgresql+asyncpg://", "postgresql://", 1))
    query = parse_qs(parsed.query)
    host = query.get("host", [parsed.hostname or "localhost"])[0]
    port = parsed.port or 5432
    user = parsed.username or "postgres"
    password = parsed.password
    target_db = (parsed.path or "/vendora_test").lstrip("/") or "vendora_test"

    async def provision() -> None:
        kwargs: dict[str, object] = {"host": host, "user": user, "database": "postgres"}
        if not str(host).startswith("/"):
            kwargs["port"] = port
        if password:
            kwargs["password"] = password
        conn = await asyncpg.connect(**kwargs)
        try:
            exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", target_db)
            if not exists:
                safe_db = target_db.replace('"', '""')
                await conn.execute(f'CREATE DATABASE "{safe_db}"')
        finally:
            await conn.close()

    asyncio.run(provision())


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Drop and recreate the test schema from the Alembic migrations."""
    if TEST_DB_URL.startswith("sqlite"):
        sqlite_file = TEST_DB_URL.split("///", 1)[-1]
        if sqlite_file and sqlite_file != ":memory:":
            Path(sqlite_file).unlink(missing_ok=True)
        _run_migrations()
        return

    _provision_postgres(TEST_DB_URL)

    from sqlalchemy import text

    async def drop_schema() -> None:
        from app.db import dispose_engine

        async with engine.begin() as connection:
            await connection.execute(text("DROP SCHEMA public CASCADE"))
            await connection.execute(text("CREATE SCHEMA public"))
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
async def other_org_headers(client: AsyncClient) -> AsyncIterator[dict[str, str]]:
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
