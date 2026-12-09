"""Liveness, readiness and API metadata endpoints."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal
from app.integrations import email_client
from app.schemas.common import HealthResponse, MetaResponse, ReadyResponse
from app.utils import utcnow

logger = logging.getLogger("vendora.health")

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    payload = {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.api_version,
        "timestamp": utcnow(),
    }
    if not settings.is_production:
        payload.update(
            env=settings.env,
            mock_ai=settings.mock_ai,
            mock_external=settings.mock_external,
            storage_backend=settings.storage_backend,
        )
    return HealthResponse(**payload)


async def _check_database() -> tuple[bool, str | None]:
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:  # pragma: no cover - depends on environment
        logger.warning("database_readiness_failed: %s", exc)
        return False, "database connection failed"


async def _check_redis() -> str:
    if settings.is_test:
        return "disabled"
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, socket_connect_timeout=1)
        await client.ping()
        await client.aclose()
        return "ok"
    except Exception:
        # Redis is optional: rate limiting transparently falls back to memory.
        return "disabled"


@router.get("/ready", response_model=ReadyResponse)
async def ready(response: Response) -> ReadyResponse:
    db_ok, detail = await _check_database()
    redis_state = await _check_redis()
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadyResponse(status="not_ready", database="error", redis=redis_state, detail=detail)
    return ReadyResponse(status="ready", database="ok", redis=redis_state)


@router.get("/api/v1/ai/models", tags=["health"])
async def ai_models() -> dict[str, Any]:
    """Failover-chain monitoring snapshot.

    Model names and circuit-breaker state only — never API keys or request
    payloads. Safe to expose for ops visibility.
    """
    from app.ai import llm_client, model_failover

    chain = model_failover.get_chain()
    return {
        "ok": True,
        "provider": llm_client.provider(),
        "primary": llm_client.model_name(),
        "chain": [m.name for m in chain.models],
        "models": chain.status(),
        "timeout_seconds": settings.ai_model_timeout_seconds,
        "cooldown_seconds": settings.ai_model_cooldown_seconds,
        "mock": llm_client.is_mock_mode(),
    }


@router.get("/api/v1/meta", response_model=MetaResponse)
async def meta() -> MetaResponse:
    email_state = await email_client.verify_provider()
    # Development-only flags are hidden from the public meta payload in
    # production so the response does not disclose the deployment shape.
    features: dict[str, Any] = {
        "max_upload_mb": settings.max_upload_mb,
        "approval_workflow": True,
        "negotiation_tones": ["ENGLISH", "HINGLISH"],
        "email_provider": email_state.get("provider", "none"),
    }
    if not settings.is_production:
        features.update(
            mock_ai=settings.mock_ai,
            mock_external=settings.mock_external,
            storage_backend=settings.storage_backend,
            dev_simulator=True,
        )
    return MetaResponse(
        name=settings.app_name,
        version=settings.api_version,
        api_version="v1",
        currency_default=settings.default_currency,
        features=features,
    )


__all__ = ["router"]
