"""Pure procurement math shared by the API, the AI layer and the test suite.

Single source of truth for Total Landed Cost and the weighted vendor score so the
backend, exports and frontend never drift from each other.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.utils import money

# Weighted scoring model (sums to 1.0)
SCORE_WEIGHTS = {
    "landed_cost": Decimal("0.50"),
    "delivery": Decimal("0.25"),
    "rating": Decimal("0.15"),
    "credit": Decimal("0.10"),
}

# Anomaly thresholds referenced by parser + scorer + UI copy
FREIGHT_ANOMALY_RATIO = Decimal("0.15")
OVER_BUDGET_TOLERANCE = Decimal("0.25")
STANDARD_GST_PERCENT = Decimal("18.00")


@dataclass(frozen=True)
class LandedCostBreakdown:
    subtotal: Decimal
    freight_cost: Decimal
    taxable_amount: Decimal
    gst_percent: Decimal
    gst_amount: Decimal
    total_landed_cost: Decimal


def landed_cost_breakdown(
    *,
    unit_price: Decimal | float | str,
    quantity: Decimal | float | str,
    freight_cost: Decimal | float | str = 0,
    gst_percent: Decimal | float | str = STANDARD_GST_PERCENT,
) -> LandedCostBreakdown:
    """`subtotal = unit_price * quantity`; `taxable = subtotal + freight`;
    `gst = taxable * gst%`; `total_landed_cost = taxable + gst`."""
    unit = Decimal(str(unit_price))
    qty = Decimal(str(quantity))
    freight = Decimal(str(freight_cost))
    gst_pct = Decimal(str(gst_percent))

    subtotal = money(unit * qty)
    freight_m = money(freight)
    taxable = money(subtotal + freight_m)
    gst_amount = money(taxable * (gst_pct / Decimal("100")))
    total = money(taxable + gst_amount)
    return LandedCostBreakdown(
        subtotal=subtotal,
        freight_cost=freight_m,
        taxable_amount=taxable,
        gst_percent=gst_pct,
        gst_amount=gst_amount,
        total_landed_cost=total,
    )


def compute_landed_cost(
    *,
    unit_price: Decimal | float | str,
    quantity: Decimal | float | str,
    freight_cost: Decimal | float | str = 0,
    gst_percent: Decimal | float | str = STANDARD_GST_PERCENT,
) -> Decimal:
    return landed_cost_breakdown(
        unit_price=unit_price,
        quantity=quantity,
        freight_cost=freight_cost,
        gst_percent=gst_percent,
    ).total_landed_cost


@dataclass(frozen=True)
class ScoreCandidate:
    quote_id: str
    vendor_name: str
    total_landed_cost: Decimal
    delivery_days: int
    credit_days: int
    vendor_rating: Decimal


@dataclass(frozen=True)
class ScoreResult:
    quote_id: str
    vendor_name: str
    ai_score: Decimal
    cost_score: Decimal
    delivery_score: Decimal
    rating_score: Decimal
    credit_score: Decimal
    is_lowest_cost: bool
    rank: int


def _clamp(value: Decimal, low: Decimal = Decimal("0"), high: Decimal = Decimal("100")) -> Decimal:
    return max(low, min(high, value))


def score_candidates(
    candidates: list[ScoreCandidate],
    *,
    deadline: date | None = None,
    today: date | None = None,
) -> list[ScoreResult]:
    """Weighted 0-100 vendor score.

    * Landed cost 50%  — best (lowest) landed cost scores 100, others scale
      inversely against it: `100 * lowest / own`.
    * Delivery 25%     — full marks inside the deadline window; decays with the
      number of days late, scaled against the shortest offered lead time.
    * Rating 15%       — vendor history normalised from a 0-5 star rating.
    * Credit 10%       — credit period normalised against the best offered.
    """
    if not candidates:
        return []

    ref_day = today or date.today()
    days_available = (
        max((deadline - ref_day).days, 1) if deadline is not None else None
    )

    lowest_cost = min(c.total_landed_cost for c in candidates)
    fastest = max(min(c.delivery_days for c in candidates), 1)
    best_credit = max(max(c.credit_days for c in candidates), 1)

    scored: list[ScoreResult] = []
    for candidate in candidates:
        cost_score = (
            Decimal("100")
            if candidate.total_landed_cost <= 0
            else _clamp(Decimal("100") * lowest_cost / candidate.total_landed_cost)
        )

        delivery_days = max(candidate.delivery_days, 0)
        if days_available is not None and delivery_days <= days_available:
            # On time: the faster the delivery, the higher the score.
            delivery_score = _clamp(
                Decimal("100") - (Decimal(delivery_days) / Decimal(days_available)) * Decimal("10")
            )
        elif days_available is not None:
            late_days = delivery_days - days_available
            delivery_score = _clamp(Decimal("85") - Decimal(late_days) * Decimal("7"))
        else:
            delivery_score = _clamp(
                Decimal("100") - (Decimal(delivery_days) / Decimal(fastest)) * Decimal("25")
            )

        rating_score = _clamp((Decimal(candidate.vendor_rating) / Decimal("5")) * Decimal("100"))
        credit_score = _clamp(Decimal(candidate.credit_days) / Decimal(best_credit) * Decimal("100"))

        ai_score = money(
            cost_score * SCORE_WEIGHTS["landed_cost"]
            + delivery_score * SCORE_WEIGHTS["delivery"]
            + rating_score * SCORE_WEIGHTS["rating"]
            + credit_score * SCORE_WEIGHTS["credit"]
        )

        scored.append(
            ScoreResult(
                quote_id=candidate.quote_id,
                vendor_name=candidate.vendor_name,
                ai_score=ai_score,
                cost_score=money(cost_score),
                delivery_score=money(delivery_score),
                rating_score=money(rating_score),
                credit_score=money(credit_score),
                is_lowest_cost=candidate.total_landed_cost == lowest_cost,
                rank=0,
            )
        )

    scored.sort(key=lambda s: (-s.ai_score, s.vendor_name))
    ranked: list[ScoreResult] = []
    for position, result in enumerate(scored, start=1):
        ranked.append(
            ScoreResult(
                quote_id=result.quote_id,
                vendor_name=result.vendor_name,
                ai_score=result.ai_score,
                cost_score=result.cost_score,
                delivery_score=result.delivery_score,
                rating_score=result.rating_score,
                credit_score=result.credit_score,
                is_lowest_cost=result.is_lowest_cost,
                rank=position,
            )
        )
    return ranked
