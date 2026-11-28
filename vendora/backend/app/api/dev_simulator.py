"""Development-only endpoints to exercise the autonomous flow in seconds.

Mounted by `app/main.py` **only when `ENV != production`**. Every route returns
404 in production so the surface cannot leak into a live deployment.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.ai import mock_payloads
from app.config import settings
from app.db import SessionLocal
from app.services.errors import VendoraHTTPError
from app.auth.dependencies import CurrentOrg, CurrentUser, DbSession
from app.enums import AuditAction, DispatchChannel, QuoteStatus, RfqStatus
from app.models import Organization, Quote, Rfq, RfqVendor, Vendor
from app.services import orchestration_service, rfq_service
from app.services.quote_service import quote_to_out
from app.services.rfq_service import audit_quietly

logger = logging.getLogger("vendora.dev")

router = APIRouter(prefix="/dev", tags=["dev-simulator"])


def _guard() -> None:
    if settings.is_production:
        raise VendoraHTTPError(404, "Not found", code="NOT_FOUND")


class SimulateRequest(BaseModel):
    rfq_id: uuid.UUID
    vendor_id: uuid.UUID | None = None
    channel: Literal["EMAIL", "WHATSAPP"] = "EMAIL"
    tone: Literal["easy", "messy"] = "easy"
    text: str | None = Field(default=None, max_length=20_000)
    attach_pdf: bool = False


@router.get("/sample-quotes")
async def sample_quotes() -> dict[str, Any]:
    _guard()
    return {"items": mock_payloads.public_catalogue()}


@router.post("/simulate-vendor-reply")
async def simulate_vendor_reply(
    payload: SimulateRequest,
    organization: CurrentOrg,
    actor: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    """Feed a realistic vendor reply through the real ingestion pipeline."""
    _guard()

    rfq = (
        await db.execute(select(Rfq).where(Rfq.id == payload.rfq_id, Rfq.org_id == organization.id))
    ).scalar_one_or_none()
    if rfq is None:
        raise VendoraHTTPError(404, "RFQ not found", code="RFQ_NOT_FOUND")
    if rfq.status in {RfqStatus.CANCELLED, RfqStatus.CLOSED, RfqStatus.PO_ISSUED}:
        raise VendoraHTTPError(
            409, "This RFQ is closed — choose an active RFQ", code="RFQ_CLOSED"
        )

    links = list(
        (
            await db.execute(select(RfqVendor).where(RfqVendor.rfq_id == rfq.id))
        )
        .scalars()
        .all()
    )
    if not links:
        raise VendoraHTTPError(400, "This RFQ has no vendors to reply", code="NO_VENDORS")

    quoted_vendor_ids = set(
        (
            await db.execute(select(Quote.vendor_id).where(Quote.rfq_id == rfq.id))
        ).scalars().all()
    )
    if payload.vendor_id is not None:
        link = next((item for item in links if item.vendor_id == payload.vendor_id), None)
        if link is None:
            raise VendoraHTTPError(
                400, "That vendor is not on this RFQ", code="VENDOR_NOT_ON_RFQ"
            )
    else:
        link = next((item for item in links if item.vendor_id not in quoted_vendor_ids), links[0])

    vendor = link.vendor or (
        await db.execute(select(Vendor).where(Vendor.id == link.vendor_id))
    ).scalar_one()

    if payload.text:
        text = payload.text
    else:
        pool = mock_payloads.samples_for_item(rfq.item_name)
        if payload.tone == "messy":
            messy = [s for s in pool if "messy" in s.key]
            text = (messy or pool)[0].text
        else:
            clean = [s for s in pool if "messy" not in s.key and "missing" not in s.key]
            text = (clean or pool)[0].text

    before = await orchestration_service.build_comparison(db, rfq=rfq)

    file_bytes: bytes | None = None
    filename: str | None = None
    content_type: str | None = None
    if payload.attach_pdf:
        file_bytes, filename = _quotation_pdf(rfq=rfq, vendor=vendor, text=text)
        content_type = "application/pdf"

    quote = await orchestration_service.ingest_quote(
        db,
        rfq=rfq,
        vendor=vendor,
        organization=organization,
        raw_text=text,
        file_bytes=file_bytes,
        filename=filename,
        content_type=content_type,
        source_channel=DispatchChannel(payload.channel),
        uploaded_by=actor,
    )
    await audit_quietly(
        db,
        org_id=organization.id,
        user_id=actor.id,
        action=AuditAction.QUOTE_RECEIVED,
        entity_type="quote",
        entity_id=quote.id,
        metadata={
            "source": "dev_simulator",
            "rfq_code": rfq.rfq_code,
            "vendor": vendor.company_name,
            "channel": payload.channel,
            "tone": payload.tone,
        },
    )
    after = await orchestration_service.build_comparison(db, rfq=rfq)
    await db.commit()
    await db.refresh(quote)

    return {
        "quote": quote_to_out(quote, vendor=vendor),
        "rfq_status": rfq.status.value,
        "comparison_delta": {
            "quotes_before": len(before.rows),
            "quotes_after": len(after.rows),
            "potential_savings_before": before.potential_savings,
            "potential_savings_after": after.potential_savings,
            "savings_change": round(after.potential_savings - before.potential_savings, 2),
            "leader": after.rows[0].vendor_name if after.rows else None,
            "leader_ai_score": after.rows[0].ai_score if after.rows else None,
        },
    }


@router.get("/pipeline/{rfq_id}")
async def pipeline(
    rfq_id: uuid.UUID, organization: CurrentOrg, _user: CurrentUser, db: DbSession
) -> dict[str, Any]:
    """Inspect the pipeline state of one RFQ (dev only)."""
    _guard()
    rfq = await orchestration_service.load_rfq_for_org(
        db, org_id=organization.id, rfq_id=rfq_id
    )
    return await orchestration_service.pipeline_snapshot(db, rfq=rfq)


@router.post("/reset-demo")
async def reset_demo(_user: CurrentUser) -> dict[str, Any]:
    """Re-seed the demo tenant (idempotent) for repeatable walkthroughs."""
    _guard()
    from app.seeder import seed_database

    async with SessionLocal() as session:
        result = await seed_database(session)
        org: Organization = result["organization"]  # type: ignore[assignment]
        rfqs = result["rfqs"]  # type: ignore[assignment]
        counts = {
            "vendors": len(result["vendors"]),  # type: ignore[arg-type]
            "rfqs": len(rfqs),
            "users": len(result["users"]),  # type: ignore[arg-type]
        }
    return {"ok": True, "org_id": str(org.id), **counts}


def _quotation_pdf(*, rfq: Rfq, vendor: Vendor, text: str) -> tuple[bytes, str]:
    """Render a believable vendor quotation PDF from the simulated reply text."""
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=f"Quotation {rfq.rfq_code}")
    styles = getSampleStyleSheet()
    rows = [
        ["Field", "Value"],
        ["Vendor", vendor.company_name],
        ["RFQ", rfq.rfq_code],
        ["Item", rfq.item_name],
    ]
    for line in text.splitlines()[:14]:
        if ":" in line:
            key, _, value = line.partition(":")
            rows.append([key.strip()[:40], value.strip()[:80]])
    table = Table(rows, colWidths=[150, 320])
    table.setStyle(
        [
            ("GRID", (0, 0), (-1, -1), 0.4, "#E2E8F0"),
            ("BACKGROUND", (0, 0), (-1, 0), "#F8FAFC"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]
    )
    doc.build(
        [
            Paragraph(f"<b>{vendor.company_name}</b>", styles["Title"]),
            Paragraph("Quotation", styles["Heading2"]),
            Spacer(1, 10),
            table,
            Spacer(1, 14),
            Paragraph(text.replace("\n", "<br/>")[:1800], styles["BodyText"]),
        ]
    )
    return buffer.getvalue(), f"quotation-{rfq.rfq_code.lower()}.pdf"


__all__ = ["router"]
