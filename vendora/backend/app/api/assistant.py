"""Premium AI assistant endpoints — real Gemini streaming, real vendor data.

* `POST /assistant/chat`    — SSE-streamed conversational replies. The assistant
  receives the conversation plus live vendor-search results (real DB rows) and
  streams the model response token by token.
* `POST /assistant/compare` — AI-generated vendor comparison over selected
  vendors, returned as structured JSON.

No mock data is substituted for real model output: in `MOCK_AI=true` mode the
LLM client streams a deterministic offline response so the UI stays fully
exercisable, and the vendor search still hits the real database.
"""

from __future__ import annotations

import json
import logging
import re
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm_client
from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.models import Vendor

logger = logging.getLogger("vendora.assistant")

router = APIRouter(prefix="/assistant", tags=["assistant"])

_SYSTEM_PROMPT = (
    "You are Vendora's AI sourcing assistant for a B2B procurement team. "
    "Help users discover vendors, compare quotations, understand landed costs "
    "and draft negotiation strategies. Be concise, professional and specific. "
    "When vendor data is provided, reference it precisely (name, rating, "
    "category, city, delivery days). Do not invent vendors or prices that are "
    "not in the provided data. Answer in the same language the user writes in."
)

_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9&'-]*")


def _keywords(text: str, limit: int = 6) -> list[str]:
    words = [w.lower() for w in _WORD_RE.findall(text or "") if w]
    stop = {
        "the", "and", "for", "with", "find", "show", "me", "vendor", "vendors",
        "compare", "a", "an", "to", "of", "in", "on", "near", "who", "what",
        "how", "is", "are", "best", "good", "help", "want", "need", "list",
    }
    seen: list[str] = []
    for word in words:
        if len(word) < 3 or word in stop or word in seen:
            continue
        seen.append(word)
        if len(seen) >= limit:
            break
    return seen


async def _search_vendors(db: AsyncSession, org_id, query: str, limit: int = 6) -> list[Vendor]:
    keywords = _keywords(query)
    if not keywords:
        stmt = (
            select(Vendor)
            .where(Vendor.org_id == org_id, Vendor.is_archived.is_(False))
            .order_by(Vendor.rating.desc())
            .limit(limit)
        )
    else:
        conditions = []
        for keyword in keywords:
            pattern = f"%{keyword}%"
            conditions.append(
                or_(
                    Vendor.company_name.ilike(pattern),
                    Vendor.category.ilike(pattern),
                    Vendor.city.ilike(pattern),
                    Vendor.contact_name.ilike(pattern),
                )
            )
        stmt = (
            select(Vendor)
            .where(Vendor.org_id == org_id, Vendor.is_archived.is_(False), or_(*conditions))
            .order_by(Vendor.rating.desc())
            .limit(limit)
        )
    return list((await db.execute(stmt)).scalars().all())


def _vendor_brief(vendor: Vendor) -> dict:
    return {
        "id": str(vendor.id),
        "company_name": vendor.company_name,
        "category": vendor.category,
        "city": vendor.city,
        "rating": float(vendor.rating),
        "avg_delivery_days": int(vendor.avg_delivery_days),
        "contact_name": vendor.contact_name,
    }


class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=8000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    context: str | None = Field(default=None, max_length=2000)


class CompareRequest(BaseModel):
    vendor_ids: list[str] = Field(min_length=2, max_length=10)
    context: str | None = Field(default=None, max_length=2000)


@router.post("/chat")
async def chat(
    payload: ChatRequest,
    request: Request,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
) -> StreamingResponse:
    last_user = next((m for m in reversed(payload.messages) if m.role == "user"), None)
    if last_user is None:
        return StreamingResponse(iter([]), media_type="text/event-stream")

    vendors = await _search_vendors(db, organization.id, last_user.content)
    vendor_context = [_vendor_brief(v) for v in vendors]

    conversation = "\n".join(f"{m.role}: {m.content}" for m in payload.messages)
    if payload.context:
        conversation += f"\ncontext: {payload.context}"

    if vendor_context:
        vendor_block = json.dumps(vendor_context, ensure_ascii=False)
        user_prompt = (
            f"Available vendors in this workspace (search results):\n{vendor_block}\n\n"
            f"Conversation:\n{conversation}\n\n"
            "Answer the user's latest message using the vendor data above where relevant. "
            "If no vendor fits, say so and suggest a refined search."
        )
    else:
        user_prompt = (
            f"Conversation:\n{conversation}\n\n"
            "No vendor search results matched. Help the user refine their search or "
            "answer generally about sourcing strategy."
        )

    served_model: str | None = None

    async def event_stream():
        nonlocal served_model

        def _note_model(model: str) -> None:
            nonlocal served_model
            if served_model is None:
                served_model = model

        try:
            async for delta in llm_client.stream_text(
                system_prompt=_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                on_model=_note_model,
            ):
                yield f"data: {json.dumps({'delta': delta})}\n\n"
            payload: dict[str, object] = {"done": True, "matched_vendors": len(vendor_context)}
            if served_model:
                payload["model"] = served_model
            yield f"data: {json.dumps(payload)}\n\n"
        except llm_client.LLMError as exc:
            logger.warning("assistant_stream_failed: %s", exc)
            payload: dict[str, object] = {"error": str(exc), "done": True}
            if served_model:
                payload["model"] = served_model
            yield f"data: {json.dumps(payload)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/compare")
async def compare(
    payload: CompareRequest,
    organization: CurrentOrg,
    _user: CurrentUser,
    db: DbSession,
) -> dict:
    vendors: list[Vendor] = []
    for vendor_id in payload.vendor_ids:
        try:
            vendor_uuid = uuid.UUID(vendor_id)
        except ValueError:
            continue
        vendor = (
            (
                await db.execute(
                    select(Vendor).where(Vendor.id == vendor_uuid, Vendor.org_id == organization.id)
                )
            )
            .scalars()
            .first()
        )
        if vendor is not None:
            vendors.append(vendor)

    if len(vendors) < 2:
        return {"ok": False, "detail": "Select at least two valid vendors to compare."}

    vendor_block = json.dumps([_vendor_brief(v) for v in vendors], ensure_ascii=False)
    user_prompt = (
        f"Compare these vendors for a B2B procurement team:\n{vendor_block}\n"
        + (f"Additional context: {payload.context}\n" if payload.context else "")
        + (
            'Return JSON: {"summary": string, "table": [{"vendor_name": string, '
            '"rating": number, "strengths": [string], "considerations": [string], '
            '"recommendation": string}], "best_for": string}'
        )
    )

    result = await llm_client.complete_json(
        system_prompt=_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema_hint="{summary, table[], best_for}",
        mock_payload={
            "summary": "Both vendors are viable; compare on landed cost, delivery and rating.",
            "table": [
                {
                    "vendor_name": v.company_name,
                    "rating": float(v.rating),
                    "strengths": ["Reliable supply"],
                    "considerations": ["Confirm lead time"],
                    "recommendation": "Shortlist",
                }
                for v in vendors
            ],
            "best_for": "Balanced sourcing decision",
        },
    )
    return {"ok": True, "comparison": result.payload or {}, "vendor_count": len(vendors)}


__all__ = ["router"]
