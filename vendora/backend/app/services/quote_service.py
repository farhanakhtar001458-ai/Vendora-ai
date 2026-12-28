"""Quote persistence: manual entry, AI-parsed uploads and inbound text.

The AI parser, storage and event dispatch are optional collaborators at this
layer: they are imported lazily so quote intake still works while those modules
are being built, and they are the real dependencies afterwards.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import AuditAction, DispatchChannel, QuoteStatus
from app.models import Organization, Quote, Rfq, User, Vendor
from app.services.costing import compute_landed_cost, landed_cost_breakdown
from app.services.errors import not_found, service_unavailable, unprocessable
from app.services.rfq_service import audit_quietly, quote_to_out, refresh_rfq_status, utc_now

logger = logging.getLogger("vendora.quotes")

_FALLBACK_ANOMALY = {
    "code": "MISSING_FIELD",
    "severity": "danger",
    "message": "Mandatory pricing fields could not be read from this document",
}


async def get_rfq_for_org(db: AsyncSession, *, org_id: uuid.UUID, rfq_id: uuid.UUID) -> Rfq:
    rfq = (await db.execute(select(Rfq).where(Rfq.id == rfq_id, Rfq.org_id == org_id))).scalar_one_or_none()
    if rfq is None:
        raise not_found("RFQ", code="RFQ_NOT_FOUND")
    return rfq


async def get_vendor_for_org(db: AsyncSession, *, org_id: uuid.UUID, vendor_id: uuid.UUID) -> Vendor:
    vendor = (
        await db.execute(
            select(Vendor).where(
                Vendor.id == vendor_id, Vendor.org_id == org_id, Vendor.is_archived.is_(False)
            )
        )
    ).scalar_one_or_none()
    if vendor is None:
        raise unprocessable(
            "Vendor is not part of this organization",
            fields={"vendor_id": "Choose an active vendor from your directory"},
            code="INVALID_VENDOR",
        )
    return vendor


async def get_quote_for_org(db: AsyncSession, *, org_id: uuid.UUID, quote_id: uuid.UUID) -> Quote:
    quote = (
        await db.execute(select(Quote).where(Quote.id == quote_id, Quote.org_id == org_id))
    ).scalar_one_or_none()
    if quote is None:
        raise not_found("Quote", code="QUOTE_NOT_FOUND")
    return quote


async def create_manual_quote(
    db: AsyncSession,
    *,
    rfq: Rfq,
    vendor: Vendor,
    actor: User,
    unit_price: float,
    gst_percent: float,
    freight_cost: float,
    credit_days: int,
    delivery_days: int,
    validity_date: date | None = None,
    raw_text: str | None = None,
    source_channel: DispatchChannel = DispatchChannel.MANUAL,
) -> Quote:
    """Persist a structured quote the buyer typed in, with server-side maths."""
    breakdown = landed_cost_breakdown(
        unit_price=unit_price,
        quantity=rfq.quantity,
        freight_cost=freight_cost,
        gst_percent=gst_percent,
    )
    quote = Quote(
        org_id=rfq.org_id,
        rfq_id=rfq.id,
        vendor_id=vendor.id,
        unit_price=Decimal(str(unit_price)).quantize(Decimal("0.01")),
        gst_percent=Decimal(str(gst_percent)).quantize(Decimal("0.01")),
        freight_cost=Decimal(str(freight_cost)).quantize(Decimal("0.01")),
        total_landed_cost=breakdown.total_landed_cost,
        credit_days=credit_days,
        delivery_days=delivery_days,
        quantity=Decimal(str(rfq.quantity)),
        validity_date=validity_date,
        ai_score=Decimal("0.00"),
        confidence_score=Decimal("1.000"),
        anomalies_json=_structural_anomalies(
            rfq=rfq, gst_percent=gst_percent, freight=freight_cost, unit_price=unit_price
        ),
        raw_text=raw_text,
        status=QuoteStatus.PARSED,
        source_channel=source_channel,
    )
    db.add(quote)
    await db.flush()
    await refresh_rfq_status(db, rfq)
    await audit_quietly(
        db,
        org_id=rfq.org_id,
        user_id=actor.id,
        action=AuditAction.QUOTE_RECEIVED,
        entity_type="quote",
        entity_id=quote.id,
        metadata={
            "rfq_code": rfq.rfq_code,
            "vendor": vendor.company_name,
            "total_landed_cost": float(breakdown.total_landed_cost),
            "source": "manual",
        },
    )
    return quote


def _structural_anomalies(
    *, rfq: Rfq, gst_percent: float, freight: float, unit_price: float
) -> list[dict[str, Any]]:
    """Cheap deterministic anomaly checks used for manual quotes."""
    anomalies: list[dict[str, Any]] = []
    subtotal = unit_price * float(rfq.quantity)
    if gst_percent <= 0:
        anomalies.append(
            {
                "code": "MISSING_GST",
                "severity": "danger",
                "message": "No GST applied — confirm whether this vendor is GST registered",
            }
        )
    if subtotal > 0 and (freight / subtotal) > 0.15:
        anomalies.append(
            {
                "code": "HIGH_FREIGHT",
                "severity": "danger",
                "message": f"Freight is {freight / subtotal * 100:.1f}% of the goods value (benchmark 15%)",
            }
        )
    if rfq.target_budget and (unit_price * float(rfq.quantity)) > float(rfq.target_budget) * 1.25:
        anomalies.append(
            {
                "code": "OVER_TARGET_BUDGET",
                "severity": "warning",
                "message": "Goods value is more than 25% above the RFQ target budget",
            }
        )
    return anomalies


async def persist_parsed_quote(
    db: AsyncSession,
    *,
    rfq: Rfq,
    vendor: Vendor,
    organization: Organization,
    parsed: Any,
    actor: User | None,
    source_channel: DispatchChannel,
    storage_key: str | None = None,
    file_name: str | None = None,
    raw_text: str | None = None,
    parse_error: str | None = None,
) -> Quote:
    """Store the outcome of AI parsing (successful, partial or failed)."""
    unit_price = getattr(parsed, "unit_price", None)
    gst_percent = getattr(parsed, "gst_percent", None)
    freight = getattr(parsed, "freight_cost", None) or Decimal("0.00")
    confidence = Decimal(str(getattr(parsed, "confidence_score", 0) or 0))

    quantity = _parsed_quantity(parsed, rfq)
    parsed_delivery_days = getattr(parsed, "delivery_days", None)
    delivery_days = (
        rfq_days_default(rfq) if parsed_delivery_days is None else int(parsed_delivery_days)
    )
    parse_failed = unit_price is None or Decimal(str(unit_price)) <= 0
    if parse_failed:
        unit_price = Decimal("0.01")  # keep the row valid; flagged as PARSING_FAILED
        gst_percent = gst_percent if gst_percent is not None else Decimal("0.00")
        confidence = Decimal("0.000")

    gst_value = Decimal(str(gst_percent)) if gst_percent is not None else Decimal("0.00")
    landed = compute_landed_cost(
        unit_price=Decimal(str(unit_price)),
        quantity=quantity,
        freight_cost=Decimal(str(freight)),
        gst_percent=gst_value,
    )

    anomalies = list(getattr(parsed, "anomalies", None) or [])
    if parse_failed:
        anomalies.append(_FALLBACK_ANOMALY)

    quote = Quote(
        org_id=rfq.org_id,
        rfq_id=rfq.id,
        vendor_id=vendor.id,
        unit_price=Decimal(str(unit_price)).quantize(Decimal("0.01")),
        gst_percent=gst_value.quantize(Decimal("0.01")),
        freight_cost=Decimal(str(freight)).quantize(Decimal("0.01")),
        total_landed_cost=landed,
        credit_days=int(getattr(parsed, "credit_days", 0) or 0),
        delivery_days=delivery_days,
        quantity=quantity,
        validity_date=getattr(parsed, "validity_date", None),
        ai_score=Decimal("0.00"),
        confidence_score=min(confidence, Decimal("1.000")),
        anomalies_json=anomalies,
        raw_text=(raw_text or getattr(parsed, "raw_text", None) or None),
        raw_file_key=storage_key,
        raw_file_name=file_name,
        status=QuoteStatus.PARSING_FAILED if parse_failed else QuoteStatus.PARSED,
        source_channel=source_channel,
    )
    db.add(quote)
    await db.flush()
    await refresh_rfq_status(db, rfq)
    await audit_quietly(
        db,
        org_id=rfq.org_id,
        user_id=actor.id if actor else None,
        action=AuditAction.QUOTE_PARSED if not parse_failed else AuditAction.QUOTE_UPLOADED,
        entity_type="quote",
        entity_id=quote.id,
        metadata={
            "rfq_code": rfq.rfq_code,
            "vendor": vendor.company_name,
            "confidence": float(confidence),
            "anomalies": [a.get("code") for a in anomalies],
            "source": source_channel.value,
            "parse_error": parse_error,
        },
    )
    return quote


def _parsed_quantity(parsed: Any, rfq: Rfq) -> Decimal:
    """Use the vendor-quoted quantity when it is present and plausible."""
    quoted = getattr(parsed, "quantity", None)
    if quoted is not None:
        try:
            value = Decimal(str(quoted))
            if value > 0:
                return value
        except (ArithmeticError, ValueError):  # pragma: no cover - defensive
            pass
    return Decimal(str(rfq.quantity))


def rfq_days_default(rfq: Rfq) -> int:
    remaining = (rfq.deadline - utc_now().date()).days
    return max(remaining, 1)


async def ingest_raw_quote(
    db: AsyncSession,
    *,
    rfq: Rfq,
    vendor: Vendor,
    organization: Organization,
    actor: User | None,
    raw_text: str | None = None,
    file_bytes: bytes | None = None,
    file_name: str | None = None,
    content_type: str | None = None,
    source_channel: DispatchChannel = DispatchChannel.WHATSAPP,
) -> Quote:
    """Run the AI parser (when available) and persist the resulting quote."""
    parser = _load_parser()
    if parser is None:
        if raw_text:
            # Parser module absent: keep the data, mark for re-parse.
            parsed = _OfflineParsed(raw_text=raw_text, total_hint=rfq.target_budget)
            return await persist_parsed_quote(
                db,
                rfq=rfq,
                vendor=vendor,
                organization=organization,
                parsed=parsed,
                actor=actor,
                source_channel=source_channel,
                raw_text=raw_text,
            )
        raise service_unavailable(
            "AI quote parsing is unavailable. Upload a CSV/XLSX or enter the quote manually.",
            code="AI_PARSER_UNAVAILABLE",
        )

    storage_key: str | None = None
    if file_bytes is not None and file_name:
        storage = _load_storage()
        if storage is not None:
            try:
                sanitized, mime = storage.validate_upload(file_name, file_bytes, content_type)
                storage_key = await storage.upload_file(
                    org_id=rfq.org_id,
                    key_prefix="quotes",
                    filename=sanitized,
                    content=file_bytes,
                    content_type=mime,
                )
                file_name = sanitized
            except Exception as exc:
                raise _storage_error(exc) from exc

    try:
        parsed = await parser.parse_quote(
            raw_text=raw_text,
            file_bytes=file_bytes,
            filename=file_name,
            content_type=content_type,
            rfq=rfq,
            vendor=vendor,
        )
    except Exception as exc:  # pragma: no cover - parser failures are environment dependent
        logger.exception("quote_parse_failed rfq=%s", rfq.rfq_code)
        return await persist_parsed_quote(
            db,
            rfq=rfq,
            vendor=vendor,
            organization=organization,
            parsed=_OfflineParsed(raw_text=raw_text or "", total_hint=None),
            actor=actor,
            source_channel=source_channel,
            storage_key=storage_key,
            file_name=file_name,
            raw_text=raw_text,
            parse_error=str(exc)[:500],
        )

    return await persist_parsed_quote(
        db,
        rfq=rfq,
        vendor=vendor,
        organization=organization,
        parsed=parsed,
        actor=actor,
        source_channel=source_channel,
        storage_key=storage_key,
        file_name=file_name,
        raw_text=raw_text,
    )


def _storage_error(exc: Exception) -> Exception:
    status = getattr(exc, "status_code", None)
    if status:
        from app.services.errors import VendoraHTTPError

        return VendoraHTTPError(
            int(status),
            str(getattr(exc, "detail", None) or exc),
            code=getattr(exc, "code", "UPLOAD_REJECTED"),
        )
    return unprocessable(f"Upload rejected: {exc}", code="UPLOAD_REJECTED")


def _load_parser():
    try:
        from app.ai import quote_parser

        return quote_parser
    except ImportError:  # pragma: no cover - only during partial builds
        return None


def _load_storage():
    try:
        from app.storage import storage_service

        return storage_service
    except ImportError:  # pragma: no cover - only during partial builds
        return None


class _OfflineParsed:
    """Minimal stand-in for `ParsedQuote` when the AI module is unavailable."""

    def __init__(self, *, raw_text: str, total_hint: Any) -> None:
        self.unit_price = None
        self.gst_percent = None
        self.freight_cost = None
        self.credit_days = None
        self.delivery_days = None
        self.validity_date = None
        self.raw_text = raw_text
        self.confidence_score = Decimal("0.000")
        self.anomalies = [
            {
                "code": "LOW_CONFIDENCE",
                "severity": "warning",
                "message": "Quote stored unparsed — review the pricing fields manually",
            }
        ]


async def quote_counts_by_rfq(db: AsyncSession, *, org_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = (
        await db.execute(
            select(Quote.rfq_id, func.count()).where(Quote.org_id == org_id).group_by(Quote.rfq_id)
        )
    ).all()
    return {rfq_id: int(count) for rfq_id, count in rows}


async def lowest_landed_costs(db: AsyncSession, *, org_id: uuid.UUID) -> dict[uuid.UUID, Decimal]:
    rows = (
        await db.execute(
            select(Quote.rfq_id, func.min(Quote.total_landed_cost))
            .where(Quote.org_id == org_id, Quote.status != QuoteStatus.REJECTED)
            .group_by(Quote.rfq_id)
        )
    ).all()
    return {rfq_id: Decimal(str(minimum)) for rfq_id, minimum in rows if minimum is not None}


__all__ = [
    "create_manual_quote",
    "get_quote_for_org",
    "get_rfq_for_org",
    "get_vendor_for_org",
    "ingest_raw_quote",
    "lowest_landed_costs",
    "persist_parsed_quote",
    "quote_counts_by_rfq",
    "quote_to_out",
]
