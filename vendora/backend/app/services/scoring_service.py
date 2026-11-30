"""Weighted vendor scoring + comparison matrix assembly.

All maths lives in `app.services.costing`; this module only maps database rows to
score candidates and shapes the API payload.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import QuoteStatus, RfqStatus
from app.models import Quote, Rfq, Vendor
from app.schemas.rfq import (
    ComparisonOut,
    ComparisonRowOut,
    ComparisonWeights,
    ScoreBreakdownOut,
)
from app.services.costing import (
    SCORE_WEIGHTS,
    ScoreCandidate,
    ScoreResult,
    score_candidates,
)
from app.services.rfq_service import build_rfq_out, utc_now


def _vendor_of(quote: Quote) -> Vendor | None:
    vendor = getattr(quote, "vendor", None)
    return vendor if isinstance(vendor, Vendor) else None


def compute_scores(
    rfq: Rfq,
    quotes: list[Quote],
    *,
    today: date | None = None,
) -> dict[uuid.UUID, ScoreResult]:
    """Score every non-rejected quote; returns `{quote_id: ScoreResult}`."""
    usable = [q for q in quotes if q.status != QuoteStatus.REJECTED]
    candidates = [
        ScoreCandidate(
            quote_id=str(q.id),
            vendor_name=(_vendor_of(q).company_name if _vendor_of(q) else "Vendor"),
            total_landed_cost=Decimal(str(q.total_landed_cost)),
            delivery_days=int(q.delivery_days or 0),
            credit_days=int(q.credit_days or 0),
            vendor_rating=Decimal(str((_vendor_of(q).rating if _vendor_of(q) else 3.5) or 0)),
        )
        for q in usable
    ]
    results = score_candidates(candidates, deadline=rfq.deadline, today=today or utc_now().date())
    by_id: dict[uuid.UUID, ScoreResult] = {}
    for result in results:
        try:
            by_id[uuid.UUID(result.quote_id)] = result
        except ValueError:  # pragma: no cover - defensive
            continue
    return by_id


async def recalculate_rfq_scores(
    db: AsyncSession, rfq: Rfq, quotes: list[Quote] | None = None
) -> dict[uuid.UUID, ScoreResult]:
    """Persist `ai_score` for every quote of `rfq` (no commit; caller decides)."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    if quotes is None:
        quotes = list(
            (
                await db.execute(
                    select(Quote)
                    .options(selectinload(Quote.vendor))
                    .where(Quote.rfq_id == rfq.id, Quote.org_id == rfq.org_id)
                )
            )
            .scalars()
            .all()
        )
    else:
        missing_vendor_ids = {q.vendor_id for q in quotes if _vendor_of(q) is None}
        if missing_vendor_ids:
            vendors = {
                v.id: v
                for v in (
                    await db.execute(
                        select(Vendor).where(Vendor.id.in_(missing_vendor_ids), Vendor.org_id == rfq.org_id)
                    )
                )
                .scalars()
                .all()
            }
            for q in quotes:
                if _vendor_of(q) is None and q.vendor_id in vendors:
                    q.vendor = vendors[q.vendor_id]
    scores = compute_scores(rfq, quotes)
    for quote in quotes:
        result = scores.get(quote.id)
        if result is not None:
            quote.ai_score = result.ai_score
        else:
            quote.ai_score = Decimal("0.00")
    await db.flush()
    return scores


def build_comparison_payload(
    rfq: Rfq,
    quotes: list[Quote],
    *,
    currency: str = "INR",
    created_by_name: str | None = None,
) -> ComparisonOut:
    """Assemble the full comparison matrix for one RFQ."""
    usable = [q for q in quotes if q.status != QuoteStatus.REJECTED]
    scores = compute_scores(rfq, usable)

    landed_values = [Decimal(str(q.total_landed_cost)) for q in usable]
    lowest = min(landed_values) if landed_values else None
    highest = max(landed_values) if landed_values else None
    potential_savings = (highest - lowest) if (lowest is not None and highest is not None) else Decimal("0")
    savings_percent = (
        (potential_savings / highest * Decimal("100")) if highest and highest > 0 else Decimal("0")
    )
    best_quote_id = None
    if scores:
        best_quote_id = min(scores.items(), key=lambda item: item[1].rank)[0]

    rows: list[ComparisonRowOut] = []
    for quote in usable:
        vendor = _vendor_of(quote)
        result = scores.get(quote.id)
        landed = Decimal(str(quote.total_landed_cost))
        gst_percent = Decimal(str(quote.gst_percent or 0))
        freight = Decimal(str(quote.freight_cost or 0))
        taxable = (landed / (1 + gst_percent / Decimal("100"))) if gst_percent else landed
        gst_amount: Decimal = (landed - taxable).quantize(Decimal("0.01"))
        unit_price = Decimal(str(quote.unit_price or 0))
        quantity = Decimal(str(getattr(quote, "quantity", None) or rfq.quantity))
        rows.append(
            ComparisonRowOut(
                quote_id=quote.id,
                vendor_id=quote.vendor_id,
                vendor_name=vendor.company_name if vendor else "Unknown vendor",
                vendor_rating=float(vendor.rating) if vendor else 0.0,
                unit_price=float(unit_price),
                quantity=float(quantity),
                freight_cost=float(freight),
                gst_percent=float(gst_percent),
                gst_amount=float(gst_amount),
                total_landed_cost=float(landed),
                credit_days=int(quote.credit_days or 0),
                delivery_days=int(quote.delivery_days or 0),
                validity_date=quote.validity_date,
                ai_score=float(result.ai_score if result else quote.ai_score or 0),
                confidence_score=float(quote.confidence_score or 0),
                anomalies=list(quote.anomalies_json or []),
                rank=result.rank if result else 0,
                is_lowest_landed_cost=bool(result.is_lowest_cost) if result else False,
                is_best_score=quote.id == best_quote_id,
                savings_vs_highest=float((highest - landed) if highest is not None else Decimal("0")),
                scores=ScoreBreakdownOut(
                    cost=float(result.cost_score if result else 0),
                    delivery=float(result.delivery_score if result else 0),
                    rating=float(result.rating_score if result else 0),
                    credit=float(result.credit_score if result else 0),
                ),
            )
        )

    rows.sort(key=lambda row: (row.rank if row.rank else 999, row.total_landed_cost))
    # Keep exactly one "lowest cost" badge when several vendors tie on price.
    if rows:
        cheapest = min(rows, key=lambda row: row.total_landed_cost)
        for row in rows:
            row.is_lowest_landed_cost = row.quote_id == cheapest.quote_id

    return ComparisonOut(
        rfq=build_rfq_out(
            rfq,
            vendor_count=len({q.vendor_id for q in quotes}),
            quote_count=len(quotes),
            lowest_landed_cost=lowest,
            currency=currency,
            created_by_name=created_by_name,
        ),
        rows=rows,
        lowest_landed_cost=float(lowest) if lowest is not None else None,
        highest_landed_cost=float(highest) if highest is not None else None,
        potential_savings=float(potential_savings),
        savings_percent=float(savings_percent.quantize(Decimal("0.01"))),
        target_budget=float(rfq.target_budget) if rfq.target_budget is not None else None,
        weights=ComparisonWeights(
            landed_cost=float(SCORE_WEIGHTS["landed_cost"]),
            delivery=float(SCORE_WEIGHTS["delivery"]),
            rating=float(SCORE_WEIGHTS["rating"]),
            credit=float(SCORE_WEIGHTS["credit"]),
        ),
    )


def winning_candidates(comparison: ComparisonOut, top_n: int = 3) -> list[ComparisonRowOut]:
    """Top `n` rows by AI score, used for counter-offer drafting."""
    return sorted(comparison.rows, key=lambda row: (-row.ai_score, row.rank))[:top_n]


def estimate_savings(quotes: list[Quote], rfq: Rfq) -> tuple[Decimal, Decimal]:
    """Return `(savings_amount, savings_percent)` between best and worst landed cost."""
    landed = sorted(Decimal(str(q.total_landed_cost)) for q in quotes if q.status != QuoteStatus.REJECTED)
    if len(landed) < 2:
        return Decimal("0.00"), Decimal("0.00")
    savings = landed[-1] - landed[0]
    percent = (savings / landed[-1] * Decimal("100")) if landed[-1] else Decimal("0")
    return savings, percent.quantize(Decimal("0.01"))


def is_rfq_decided(rfq: Rfq) -> bool:
    return rfq.status in {RfqStatus.APPROVED, RfqStatus.PO_ISSUED, RfqStatus.CLOSED}


def as_dict(comparison: ComparisonOut) -> dict[str, Any]:
    """JSON-safe dict for exports and logs."""
    return comparison.model_dump(mode="json")


__all__ = [
    "as_dict",
    "build_comparison_payload",
    "compute_scores",
    "estimate_savings",
    "is_rfq_decided",
    "recalculate_rfq_scores",
    "winning_candidates",
]
