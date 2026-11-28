"""Counter-offer draft editing and human-confirmed dispatch."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.schemas.rfq import NegotiationDraftOut
from app.services.errors import forbidden
from app.services.negotiation_service import draft_to_out, get_draft_for_org, send_draft, update_draft

router = APIRouter(prefix="/negotiations", tags=["negotiations"])

_BUYER_ROLES = {"ADMIN", "BUYER"}


def _require_buyer(actor) -> None:  # noqa: ANN001 - User row
    if actor.role.value not in _BUYER_ROLES:
        raise forbidden(
            "Only ADMIN or BUYER can negotiate with vendors", code="ROLE_FORBIDDEN"
        )


@router.patch("/{draft_id}", response_model=NegotiationDraftOut)
async def patch_draft(
    draft_id: uuid.UUID,
    payload: dict,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> NegotiationDraftOut:
    _require_buyer(actor)
    draft = await get_draft_for_org(db, org_id=organization.id, draft_id=draft_id)
    allowed = {"subject", "message_body", "tone", "channel"}
    unknown = set(payload) - allowed
    if unknown:
        from app.services.errors import bad_request

        raise bad_request(f"Unsupported fields: {', '.join(sorted(unknown))}", code="INVALID_FIELDS")

    updated = await update_draft(
        db,
        draft=draft,
        actor=actor,
        subject=payload.get("subject"),
        message_body=payload.get("message_body"),
        tone=payload.get("tone"),
        channel=_channel(payload.get("channel")),
    )
    return NegotiationDraftOut(**draft_to_out(updated))


@router.post("/{draft_id}/send", response_model=NegotiationDraftOut)
async def send(draft_id: uuid.UUID, organization: CurrentOrg, actor: CurrentUser, db: DbSession) -> NegotiationDraftOut:
    """Explicit human confirmation — the only path that emits a counter-offer."""
    _require_buyer(actor)
    draft = await get_draft_for_org(db, org_id=organization.id, draft_id=draft_id)
    sent = await send_draft(db, draft=draft, organization=organization, actor=actor)
    return NegotiationDraftOut(**draft_to_out(sent))


def _channel(value: str | None):
    if value is None:
        return None
    from app.enums import DispatchChannel

    try:
        return DispatchChannel(value)
    except ValueError as exc:
        from app.services.errors import bad_request

        raise bad_request("channel must be EMAIL or WHATSAPP", code="INVALID_CHANNEL") from exc


__all__ = ["router", "draft_to_out"]
