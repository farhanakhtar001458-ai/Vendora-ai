"""Vendor discovery for a voice campaign.

Ranks the tenant's vendors for an RFQ on category, specifications, location,
availability, past performance, rating and MOQ. Every candidate carries the reasons
behind its score so the buyer sees *why* a vendor is on the list before any call is
placed. Vendors that cannot legally or technically be called are excluded with a reason.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Rfq, Vendor, VoiceCall

MAX_CANDIDATES = 25


def _text(value: Any) -> str:
    return (str(value) if value is not None else "").strip().lower()


def _keywords(text: str) -> set[str]:
    return {word for word in "".join(ch if ch.isalnum() else " " for ch in text.lower()).split() if len(word) > 2}


def _deadline_days(rfq: Rfq) -> int | None:
    if not rfq.deadline:
        return None
    from datetime import date

    return (rfq.deadline - date.today()).days


async def discover_vendors(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    rfq: Rfq,
    category: str | None = None,
    city: str | None = None,
    limit: int = MAX_CANDIDATES,
) -> list[dict[str, Any]]:
    """Return scored candidates plus excluded vendors, best first."""
    vendors = (
        await db.execute(
            select(Vendor).where(Vendor.org_id == org_id, Vendor.is_archived.is_(False)).order_by(Vendor.company_name)
        )
    ).scalars().all()
    called = set(
        (
            await db.execute(
                select(VoiceCall.vendor_id).where(VoiceCall.org_id == org_id, VoiceCall.rfq_id == rfq.id)
            )
        ).scalars().all()
    )

    requirements = rfq.requirements_json or {}
    wanted_city = _text(city or requirements.get("delivery_location") or requirements.get("city"))
    wanted_category = _text(category or requirements.get("category"))
    item_words = _keywords(f"{rfq.item_name} {rfq.specs or ''}")
    quantity = Decimal(str(rfq.quantity)) if rfq.quantity is not None else None
    deadline_days = _deadline_days(rfq)

    results: list[dict[str, Any]] = []
    for vendor in vendors:
        reasons: list[str] = []
        exclusions: list[str] = []
        score = 0.0

        vendor_category = _text(vendor.category)
        if wanted_category and vendor_category == wanted_category:
            score += 35
            reasons.append(f"Category matches {vendor.category}")
        elif vendor_category and (vendor_category in item_words or item_words & _keywords(vendor_category)):
            score += 22
            reasons.append(f"Category {vendor.category} is related to the requirement")
        elif wanted_category:
            exclusions.append(f"Category {vendor.category or 'unknown'} does not match {category or requirements.get('category')}")
        else:
            score += 10
            reasons.append("No category filter applied")

        rating = float(vendor.rating or 0)
        score += 20 * max(0.0, min(rating, 5.0)) / 5.0
        if rating:
            reasons.append(f"Rating {rating:.1f}/5")

        if deadline_days is not None and deadline_days > 0 and vendor.avg_delivery_days:
            if vendor.avg_delivery_days <= deadline_days:
                score += 15
                reasons.append(f"Average delivery {vendor.avg_delivery_days} days fits the {deadline_days}-day deadline")
            else:
                score += 15 * max(0.0, deadline_days / vendor.avg_delivery_days) / 2
                reasons.append(
                    f"Average delivery {vendor.avg_delivery_days} days is slower than the {deadline_days}-day deadline"
                )

        vendor_city = _text(vendor.city)
        if wanted_city:
            if vendor_city and (vendor_city == wanted_city or vendor_city in wanted_city or wanted_city in vendor_city):
                score += 10
                reasons.append(f"Located in {vendor.city}")
            else:
                reasons.append(f"Located in {vendor.city or 'unknown city'} (not {city or requirements.get('delivery_location')})")

        availability = (vendor.availability_status or "AVAILABLE").upper()
        if availability == "AVAILABLE":
            score += 10
            reasons.append("Available")
        elif availability == "LIMITED":
            score += 5
            reasons.append("Limited availability")
        else:
            exclusions.append(f"Availability is {availability}")

        moq = Decimal(str(vendor.min_order_quantity)) if vendor.min_order_quantity is not None else None
        if moq is not None and quantity is not None:
            if moq <= quantity:
                score += 10
                reasons.append(f"MOQ {moq.normalize():f} is within the required quantity")
            else:
                exclusions.append(f"MOQ {moq.normalize():f} exceeds the required quantity {quantity.normalize():f}")

        if not vendor.phone:
            exclusions.append("No phone number on file")
        if not vendor.voice_consent:
            exclusions.append("No voice-call consent on file")
        if vendor.id in called:
            exclusions.append("Already called for this RFQ")

        results.append(
            {
                "vendor_id": str(vendor.id),
                "company_name": vendor.company_name,
                "contact_name": vendor.contact_name,
                "category": vendor.category,
                "city": vendor.city,
                "rating": float(vendor.rating or 0),
                "avg_delivery_days": vendor.avg_delivery_days,
                "min_order_quantity": str(moq) if moq is not None else None,
                "availability_status": availability,
                "phone_masked": vendor.phone_masked,
                "voice_consent": bool(vendor.voice_consent),
                "score": round(score, 2),
                "reasons": reasons,
                "eligible": not exclusions,
                "exclusion_reason": "; ".join(exclusions) or None,
            }
        )

    eligible = sorted((row for row in results if row["eligible"]), key=lambda row: (-row["score"], row["company_name"]))
    excluded = sorted((row for row in results if not row["eligible"]), key=lambda row: row["company_name"])
    return (eligible[: max(1, min(limit, MAX_CANDIDATES))] + excluded)[:MAX_CANDIDATES]


__all__ = ["MAX_CANDIDATES", "discover_vendors"]
