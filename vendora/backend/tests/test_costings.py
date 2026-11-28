"""Pure unit tests for the procurement maths and scoring model."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.services.costing import (
    SCORE_WEIGHTS,
    ScoreCandidate,
    compute_landed_cost,
    landed_cost_breakdown,
    score_candidates,
)

pytestmark = pytest.mark.unit


def test_landed_cost_formula_matches_contract():
    breakdown = landed_cost_breakdown(
        unit_price=Decimal("72.50"),
        quantity=Decimal("1200"),
        freight_cost=Decimal("1800"),
        gst_percent=Decimal("18"),
    )
    assert breakdown.subtotal == Decimal("87000.00")
    assert breakdown.taxable_amount == Decimal("88800.00")
    assert breakdown.gst_amount == Decimal("15984.00")
    assert breakdown.total_landed_cost == Decimal("104784.00")
    assert breakdown.total_landed_cost == compute_landed_cost(
        unit_price="72.50", quantity="1200", freight_cost="1800", gst_percent="18"
    )


def test_zero_gst_and_zero_freight():
    assert compute_landed_cost(unit_price=10, quantity=5, freight_cost=0, gst_percent=0) == Decimal("50.00")


def test_rounding_is_half_up_to_paise():
    breakdown = landed_cost_breakdown(unit_price="10.005", quantity=3, freight_cost="0.01", gst_percent="18")
    assert breakdown.total_landed_cost == breakdown.taxable_amount + breakdown.gst_amount
    assert breakdown.total_landed_cost.as_tuple().exponent == -2


def test_weights_sum_to_one():
    assert sum(SCORE_WEIGHTS.values()) == Decimal("1.0")


def test_scoring_ranks_cheapest_and_fastest_first():
    deadline = date.today() + timedelta(days=20)
    candidates = [
        ScoreCandidate("a", "Cheap & Fast", Decimal("100000"), 5, 30, Decimal("4.5")),
        ScoreCandidate("b", "Expensive", Decimal("130000"), 15, 10, Decimal("3.0")),
        ScoreCandidate("c", "Balanced", Decimal("110000"), 9, 20, Decimal("4.0")),
    ]
    results = score_candidates(candidates, deadline=deadline)
    assert [r.rank for r in results] == [1, 2, 3]
    assert results[0].quote_id == "a"
    assert results[0].is_lowest_cost is True
    assert results[0].ai_score >= results[1].ai_score >= results[2].ai_score
    assert all(Decimal("0") <= r.ai_score <= Decimal("100") for r in results)


def test_delivery_score_decays_when_late():
    deadline = date.today() + timedelta(days=10)
    results = score_candidates(
        [
            ScoreCandidate("on", "On time", Decimal("100000"), 8, 10, Decimal("4")),
            ScoreCandidate("late", "Late", Decimal("100000"), 25, 10, Decimal("4")),
        ],
        deadline=deadline,
    )
    by_id = {result.quote_id: result for result in results}
    assert by_id["on"].delivery_score > by_id["late"].delivery_score
    assert by_id["on"].ai_score > by_id["late"].ai_score


def test_empty_candidate_list_is_safe():
    assert score_candidates([], deadline=date.today()) == []
