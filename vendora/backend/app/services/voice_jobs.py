"""Durable background jobs for AI voice procurement.

The app has no Celery/RQ worker, so jobs live in `voice_jobs` and are executed by a
lightweight loop inside the API process. Row-level locking (`FOR UPDATE SKIP LOCKED`
on PostgreSQL) makes it safe to run the loop in every API worker.

Job types: dial the vendor, dial the buyer, hold timeout, finalize, retry, provider
polling, transcription, and the mock simulator.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.enums import VoiceJobStatus, VoiceJobType
from app.models import VoiceJob

logger = logging.getLogger("vendora.voice.jobs")

JobHandler = Callable[[AsyncSession, VoiceJob], Awaitable[None]]

STALE_LOCK_SECONDS = 600
BACKOFF_SECONDS = (30, 120, 600)


def utcnow() -> datetime:
    return datetime.now(UTC)


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


async def enqueue_job(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    job_type: VoiceJobType,
    call_id: uuid.UUID | None = None,
    campaign_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
    run_at: datetime | None = None,
    max_attempts: int = 3,
) -> VoiceJob:
    """Add a job to the queue (flushed into the caller's transaction)."""
    job = VoiceJob(
        org_id=org_id,
        job_type=job_type,
        status=VoiceJobStatus.PENDING,
        call_id=call_id,
        campaign_id=campaign_id,
        payload_json=payload or {},
        run_at=run_at or utcnow(),
        attempts=0,
        max_attempts=max(1, max_attempts),
    )
    db.add(job)
    await db.flush()
    return job


async def claim_due_jobs(db: AsyncSession, *, limit: int = 5, owner: str | None = None) -> list[VoiceJob]:
    """Claim up to `limit` due jobs. Safe under concurrency (skip locked)."""
    now = utcnow()
    stale_before = now - timedelta(seconds=STALE_LOCK_SECONDS)
    stmt = (
        select(VoiceJob)
        .where(
            VoiceJob.status == VoiceJobStatus.PENDING,
            VoiceJob.run_at <= now,
        )
        .order_by(VoiceJob.run_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    jobs = list((await db.execute(stmt)).scalars().all())
    for job in jobs:
        job.status = VoiceJobStatus.RUNNING
        job.locked_at = now
        job.locked_by = owner or worker_id()
        job.attempts += 1
    # Recover jobs abandoned by a crashed worker.
    stale = (
        await db.execute(
            select(VoiceJob).where(
                VoiceJob.status == VoiceJobStatus.RUNNING,
                VoiceJob.locked_at.is_not(None),
                VoiceJob.locked_at < stale_before,
            )
        )
    ).scalars().all()
    for job in stale:
        logger.warning("voice_job_stale_recovered job_id=%s", job.id)
        job.status = VoiceJobStatus.PENDING
        job.locked_at = None
        job.locked_by = None
    await db.flush()
    return jobs


def _handler(job_type: VoiceJobType) -> JobHandler | None:
    from app.services import voice_service  # local import avoids a circular dependency

    return voice_service.JOB_HANDLERS.get(job_type)


async def run_job(db: AsyncSession, job: VoiceJob) -> bool:
    """Execute one claimed job. Returns True on success."""
    handler = _handler(job.job_type)
    if handler is None:
        logger.error("voice_job_no_handler job_type=%s", job.job_type)
        job.status = VoiceJobStatus.FAILED
        job.last_error = "no handler registered"
        await db.flush()
        return False
    try:
        await handler(db, job)
    except Exception as exc:  # noqa: BLE001 - a job must never kill the worker loop
        logger.exception("voice_job_failed job_id=%s type=%s", job.id, job.job_type)
        job.last_error = f"{type(exc).__name__}: {exc}"[:500]
        if job.attempts < job.max_attempts:
            delay = BACKOFF_SECONDS[min(job.attempts - 1, len(BACKOFF_SECONDS) - 1)]
            job.status = VoiceJobStatus.PENDING
            job.run_at = utcnow() + timedelta(seconds=delay)
            job.locked_at = None
            job.locked_by = None
        else:
            job.status = VoiceJobStatus.FAILED
        await db.flush()
        return False
    job.status = VoiceJobStatus.DONE
    job.last_error = None
    job.locked_at = None
    job.locked_by = None
    await db.flush()
    return True


async def run_due_jobs(db: AsyncSession, *, limit: int = 5, owner: str | None = None) -> int:
    """Claim and run due jobs in `db`. Returns the number of jobs processed."""
    jobs = await claim_due_jobs(db, limit=limit, owner=owner)
    processed = 0
    for job in jobs:
        await run_job(db, job)
        processed += 1
    return processed


async def drain_jobs(*, limit: int = 50, passes: int = 5) -> int:
    """Run every due job (tests / CLI). Each pass uses its own session and commits."""
    total = 0
    for _ in range(passes):
        async with SessionLocal() as db:
            processed = await run_due_jobs(db, limit=limit, owner="drain")
            await db.commit()
        total += processed
        if processed == 0:
            break
    return total


async def worker_loop(stop: asyncio.Event, *, interval: float = 1.5) -> None:
    """Poll the queue until `stop` is set. One session per iteration."""
    owner = worker_id()
    logger.info("voice_worker_started owner=%s", owner)
    while not stop.is_set():
        processed = 0
        try:
            async with SessionLocal() as db:
                processed = await run_due_jobs(db, limit=5, owner=owner)
                await db.commit()
        except Exception:  # noqa: BLE001 - keep the loop alive
            logger.exception("voice_worker_iteration_failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval if processed == 0 else 0.1)
        except TimeoutError:
            continue
    logger.info("voice_worker_stopped owner=%s", owner)


__all__ = [
    "BACKOFF_SECONDS",
    "JobHandler",
    "claim_due_jobs",
    "drain_jobs",
    "enqueue_job",
    "run_due_jobs",
    "run_job",
    "worker_id",
    "worker_loop",
]
