"""Transparent comparison of voice quotations.

The engine ranks vendors on each criterion separately (lowest unit price, lowest known
total, fastest delivery, best warranty) and computes an overall score from **configurable,
returned weights**. It never auto-selects a winner: ``recommended_vendor_id`` is always
``None`` and ``requires_buyer_decision`` is always ``True``.

Missing data is never treated as zero. A vendor that did not state a component gets no
credit for it, the component is listed as missing, and the overall score reports its
``coverage`` (the share of weight that could actually be evaluated).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

CRITERIA: tuple[str, ...] = ("unit_price", "known_total", "delivery_days", "warranty_months")

CRITERION_LABELS: dict[str, str] = {
    "unit_price": "Lowest unit price",
    "known_total": "Lowest known total",
    "delivery_days": "Fastest delivery",
    "warranty_months": "Best warranty",
}

#: Lower is better for every criterion except warranty.
HIGHER_IS_BETTER = {"warranty_months"}

DEFAULT_WEIGHTS: dict[str, float] = {
    "unit_price": 0.40,
    "known_total": 0.25,
    "delivery_days": 0.20,
    "warranty_months": 0.15,
}


class ComparisonError(ValueError):
    """Invalid comparison input (unknown criterion, bad weight)."""


def normalise_weights(weights: dict[str, Any] | None) -> dict[str, float]:
    """Validate and renormalise weights so they sum to 1.

    Any non-negative numbers are accepted (2 and 2 become 0.5 and 0.5) so the UI can
    expose plain importance sliders; the normalised weights are returned with every
    comparison result.
    """
    chosen = dict(DEFAULT_WEIGHTS) if not weights else {key: float(value) for key, value in weights.items()}
    unknown = set(chosen) - set(CRITERIA)
    if unknown:
        raise ComparisonError(f"Unknown comparison criteria: {', '.join(sorted(unknown))}")
    for key, value in chosen.items():
        if value < 0:
            raise ComparisonError(f"Weight for {key} cannot be negative")
    total = sum(chosen.values())
    if total <= 0:
        raise ComparisonError("At least one comparison weight must be greater than zero")
    return {key: chosen.get(key, 0.0) / total for key in CRITERIA}


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:  # noqa: BLE001 - defensive
        return None


def _score(value: Decimal, best: Decimal, worst: Decimal, *, higher_is_better: bool) -> float:
    if best == worst:
        return 1.0
    if higher_is_better:
        return float((value - worst) / (best - worst))
    return float((worst - value) / (worst - best))


def compare(quotations: list[dict[str, Any]], weights: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compare quotations.

    Each quotation dict must contain ``vendor_id`` and ``vendor_name`` plus any of
    ``unit_price``, ``known_total``, ``delivery_days``, ``warranty_months``.
    """
    normalised_weights = normalise_weights(weights)
    rows: list[dict[str, Any]] = []
    for quotation in quotations:
        rows.append(
            {
                "vendor_id": str(quotation.get("vendor_id")),
                "vendor_name": quotation.get("vendor_name") or "",
                "call_id": str(quotation["call_id"]) if quotation.get("call_id") else None,
                "quotation_id": str(quotation["quotation_id"]) if quotation.get("quotation_id") else None,
                "values": {key: _decimal(quotation.get(key)) for key in CRITERIA},
                "missing": [key for key in CRITERIA if _decimal(quotation.get(key)) is None],
                "is_simulated": bool(quotation.get("is_simulated")),
            }
        )

    # Per-criterion best/worst across vendors that actually provided the value.
    bounds: dict[str, tuple[Decimal, Decimal] | None] = {}
    for key in CRITERIA:
        present = [row["values"][key] for row in rows if row["values"][key] is not None]
        bounds[key] = (min(present), max(present)) if present else None

    for row in rows:
        components: dict[str, Any] = {}
        weighted_sum = 0.0
        available_weight = 0.0
        for key in CRITERIA:
            value = row["values"][key]
            weight = normalised_weights[key]
            if value is None or bounds[key] is None:
                components[key] = {
                    "label": CRITERION_LABELS[key],
                    "value": None,
                    "weight": round(weight, 4),
                    "score": None,
                    "weighted": None,
                    "status": "not_provided",
                }
                continue
            low, high = bounds[key]
            best, worst = (high, low) if key in HIGHER_IS_BETTER else (low, high)
            score = max(0.0, min(1.0, _score(value, best, worst, higher_is_better=key in HIGHER_IS_BETTER)))
            weighted = score * weight
            weighted_sum += weighted
            available_weight += weight
            components[key] = {
                "label": CRITERION_LABELS[key],
                "value": str(value),
                "weight": round(weight, 4),
                "score": round(score, 4),
                "weighted": round(weighted, 4),
                "status": "evaluated",
            }
        overall = weighted_sum / available_weight if available_weight > 0 else None
        row["components"] = components
        row["coverage"] = round(available_weight, 4)
        row["overall_score"] = round(overall, 4) if overall is not None else None

    rankings: dict[str, list[dict[str, Any]]] = {}
    for key in CRITERIA:
        ordered = sorted(
            (row for row in rows if row["values"][key] is not None),
            key=lambda row: row["values"][key],
            reverse=key in HIGHER_IS_BETTER,
        )
        rankings[key] = [
            {
                "rank": index + 1,
                "vendor_id": row["vendor_id"],
                "vendor_name": row["vendor_name"],
                "value": str(row["values"][key]),
            }
            for index, row in enumerate(ordered)
        ]

    overall_ranking = sorted(
        (row for row in rows if row["overall_score"] is not None),
        key=lambda row: (-row["overall_score"], -row["coverage"]),
    )

    return {
        "criteria": [{"key": key, "label": CRITERION_LABELS[key], "higher_is_better": key in HIGHER_IS_BETTER} for key in CRITERIA],
        "weights": {key: round(value, 4) for key, value in normalised_weights.items()},
        "vendors": rows,
        "rankings": rankings,
        "overall_ranking": [
            {
                "rank": index + 1,
                "vendor_id": row["vendor_id"],
                "vendor_name": row["vendor_name"],
                "overall_score": row["overall_score"],
                "coverage": row["coverage"],
                "missing": row["missing"],
            }
            for index, row in enumerate(overall_ranking)
        ],
        "vendors_with_incomplete_data": [row["vendor_id"] for row in rows if row["missing"]],
        "recommended_vendor_id": None,
        "requires_buyer_decision": True,
        "note": (
            "Rankings are decision support only. The engine never selects a vendor automatically and "
            "never treats a missing value as zero; the buyer decides."
        ),
    }


__all__ = [
    "CRITERIA",
    "CRITERION_LABELS",
    "DEFAULT_WEIGHTS",
    "ComparisonError",
    "compare",
    "normalise_weights",
]
