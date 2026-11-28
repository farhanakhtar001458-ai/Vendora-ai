"""Tenant-scoped audit trail endpoint (append-only records)."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.schemas.common import ListEnvelope, page_bounds
from app.services.audit_service import list_audit_logs

router = APIRouter(prefix="/audit-logs", tags=["audit"])


class AuditLogOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    user_id: uuid.UUID | None = None
    user_name: str | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    metadata: dict = {}
    ip_address: str | None = None
    created_at: datetime


@router.get("", response_model=ListEnvelope[AuditLogOut])
async def get_audit_logs(
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    user_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ListEnvelope[AuditLogOut]:
    safe_limit, safe_offset = page_bounds(limit, offset)
    rows, total, user_names = await list_audit_logs(
        db,
        org_id=organization.id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        user_id=user_id,
        limit=safe_limit,
        offset=safe_offset,
    )
    items = [
        AuditLogOut(
            id=row.id,
            org_id=row.org_id,
            user_id=row.user_id,
            user_name=user_names.get(row.user_id) if row.user_id else None,
            action=row.action.value if hasattr(row.action, "value") else str(row.action),
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            metadata=row.metadata_json or {},
            ip_address=row.ip_address,
            created_at=row.created_at,
        )
        for row in rows
    ]
    return ListEnvelope[AuditLogOut](items=items, total=total, limit=safe_limit, offset=safe_offset)


__all__ = ["router"]
