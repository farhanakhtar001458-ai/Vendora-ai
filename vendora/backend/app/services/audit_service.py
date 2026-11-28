"""Append-only audit trail for every tenant action.

Audit writes must never break a business transaction: `log_audit` records the row,
flushes it into the caller's transaction, and swallows (logs) any failure.
There are deliberately no update/delete helpers — `audit_logs` is immutable by
contract.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import AuditAction
from app.models import AuditLog, User

logger = logging.getLogger("vendora.audit")


async def log_audit(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID | None,
    action: AuditAction | str,
    entity_type: str,
    entity_id: str | uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog | None:
    """Persist one immutable audit record.

    Returns the row (flushed, not committed) or ``None`` when auditing failed —
    callers must never depend on the return value for control flow.
    """
    try:
        action_value = action.value if isinstance(action, AuditAction) else str(action)
        entry = AuditLog(
            org_id=org_id,
            user_id=user_id,
            action=AuditAction(action_value),
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            metadata_json=metadata or {},
            ip_address=ip_address,
        )
        db.add(entry)
        await db.flush()
        return entry
    except Exception:  # pragma: no cover - defensive: auditing must never raise
        logger.exception(
            "audit_write_failed",
            extra={"org_id": str(org_id), "action": str(action), "entity_type": entity_type},
        )
        return None


def _filtered_query(
    org_id: uuid.UUID,
    *,
    entity_type: str | None,
    entity_id: str | None,
    action: str | None,
    user_id: uuid.UUID | None,
) -> Select[tuple[AuditLog]]:
    stmt = select(AuditLog).where(AuditLog.org_id == org_id)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == str(entity_id))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    return stmt


async def list_audit_logs(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    user_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int, dict[uuid.UUID, str]]:
    """Return `(rows, total, user_names)` newest first, scoped to `org_id`."""
    base = _filtered_query(
        org_id, entity_type=entity_type, entity_id=entity_id, action=action, user_id=user_id
    )
    total = (
        await db.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()

    stmt = base.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)
    rows = list((await db.execute(stmt)).scalars().all())

    user_names: dict[uuid.UUID, str] = {}
    if rows:
        user_ids = {r.user_id for r in rows if r.user_id}
        if user_ids:
            users = (
                await db.execute(
                    select(User.id, User.full_name).where(
                        User.org_id == org_id, User.id.in_(user_ids)
                    )
                )
            ).all()
            user_names = {uid: name for uid, name in users}
    return rows, int(total), user_names
