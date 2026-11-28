"""Counter-offer drafting for the top-ranked vendors.

Guarantees:
* **No competitor leakage** — `redact_competitor_names` strips vendor names,
  bid counts and ranks from the final text even if a model misbehaves.
* **No surprises** — target price is clamped so it never exceeds the vendor's
  current unit price, and the response window is a concrete 48 hours.
* **Deterministic fallback** — `MOCK_AI=true` (and any LLM failure) produces the
  same well-formed, leverage-backed message every time.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.ai.llm_client import LLMError, complete_json, is_mock_mode
from app.ai.prompts import NEGOTIATION_SYSTEM_PROMPT, negotiation_user_prompt
from app.enums import Tone

logger = logging.getLogger("vendora.ai.negotiation")

NEGOTIATION_JSON_SCHEMA = '{"subject": string, "body": string, "target_unit_price": number}'
_MAX_SUBJECT = 90


@dataclass(slots=True)
class NegotiationMessage:
    subject: str
    body: str
    tone: str
    target_price: Decimal | None = None
    used_mock: bool = True


def _money(value: Decimal) -> str:
    """Indian digit grouping for ₹ amounts (145000 -> 1,45,000; 68.9 -> 68.90)."""
    amount = Decimal(str(value))
    has_paise = amount != amount.to_integral_value()
    quantised = int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    negative = quantised < 0
    digits = str(abs(quantised))
    if len(digits) <= 3:
        grouped = digits
    else:
        head, tail = digits[:-3], digits[-3:]
        chunks = []
        while len(head) > 2:
            chunks.insert(0, head[-2:])
            head = head[:-2]
        if head:
            chunks.insert(0, head)
        grouped = ",".join(chunks + [tail])
    suffix = ""
    if has_paise:
        paise = (abs(amount) - abs(amount).to_integral_value(rounding="ROUND_FLOOR")) * 100
        suffix = f".{int(round(paise)):02d}"
    return f"{'-' if negative else ''}{grouped}{suffix}"


def compute_target_price(unit_price: Decimal, benchmark_unit_price: Decimal | None = None) -> Decimal:
    """Target a 2-5% reduction per unit, floored at 88% of the quote.

    `benchmark_unit_price` is the best *per-unit* price observed on the RFQ (not a
    total landed cost); it only ever deepens the ask, never softens it.
    """
    unit = Decimal(str(unit_price))
    if unit <= 0:
        return unit
    discount = Decimal("0.03")
    if benchmark_unit_price and benchmark_unit_price > 0:
        ratio = Decimal(str(benchmark_unit_price)) / unit
        if ratio < Decimal("1"):
            discount = min(Decimal("0.05"), max(Decimal("0.02"), Decimal("1") - ratio))
    target = (unit * (Decimal("1") - discount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    floor = (unit * Decimal("0.88")).quantize(Decimal("0.01"))
    target = max(target, floor)
    return min(target, unit)


def redact_competitor_names(body: str, other_names: list[str]) -> str:
    """Remove any other vendor identity or bid-statistics language."""
    cleaned = body
    for name in other_names:
        if name and len(name) > 2:
            cleaned = re.sub(re.escape(name), "another supplier", cleaned, flags=re.IGNORECASE)
            for token in name.split():
                if len(token) > 4 and token.lower() not in {"traders", "industries", "solutions"}:
                    cleaned = re.sub(
                        rf"\b{re.escape(token)}\b", "another supplier", cleaned, flags=re.IGNORECASE
                    )
    leakage_patterns = [
        r"other (?:vendors?|suppliers?|bidders?)",
        r"compet(?:ing|itors?)",
        r"\d+\s+(?:vendors?|bids?|suppliers?|quotations?|quotes?)",
        r"lowest (?:bid|quote|offer)",
        r"ranked?\s+\d",
        r"L\d\b",
    ]
    for pattern in leakage_patterns:
        cleaned = re.sub(pattern, "market terms", cleaned, flags=re.IGNORECASE)
    return cleaned


def _subject_for(rfq: Any, tone: str) -> str:
    code = str(getattr(rfq, "rfq_code", "RFQ"))
    item = str(getattr(rfq, "item_name", "requirement"))
    prefix = "Counter-offer" if tone.upper() != "HINGLISH" else "Rate discussion"
    subject = f"{prefix} · {code} · {item}"
    return subject[:_MAX_SUBJECT]


def fallback_counter_offer(
    *,
    rfq: Any,
    quote: Any,
    vendor: Any,
    organization: Any = None,
    tone: Tone | str = Tone.ENGLISH,
    benchmark_landed_cost: Decimal | None = None,
    rank: int = 1,
) -> NegotiationMessage:
    """Deterministic, polite, leverage-backed counter-offer (per-unit benchmark)."""
    tone_value = tone.value if isinstance(tone, Tone) else str(tone).upper()
    unit_price = Decimal(str(getattr(quote, "unit_price", 0) or 0))
    quantity = Decimal(str(getattr(quote, "quantity", None) or getattr(rfq, "quantity", 1) or 1))
    freight = Decimal(str(getattr(quote, "freight_cost", 0) or 0))
    credit_days = int(getattr(quote, "credit_days", 0) or 0)
    delivery_days = int(getattr(quote, "delivery_days", 0) or 0)
    unit = str(getattr(rfq, "unit", "unit"))
    item = str(getattr(rfq, "item_name", "the item"))
    code = str(getattr(rfq, "rfq_code", "the RFQ"))
    deadline = getattr(rfq, "deadline", None)
    deadline_text = deadline.strftime("%d %b %Y") if hasattr(deadline, "strftime") else "the agreed date"
    buyer_org = str(getattr(organization, "name", "our procurement team"))
    contact = str(getattr(vendor, "contact_name", "") or getattr(vendor, "company_name", "Sir/Madam"))

    target = compute_target_price(unit_price, benchmark_landed_cost)
    saving_per_unit = (unit_price - target).max(Decimal("0"))
    order_saving = (saving_per_unit * quantity).quantize(Decimal("0.01"))
    gst_percent = Decimal(str(getattr(quote, "gst_percent", 18) or 18))

    if tone_value == "HINGLISH":
        body = (
            f"Namaste {contact},\n\n"
            f"{code} ({item}) ke liye aapke quote ke liye dhanyavaad. Aapka rate "
            f"₹{_money(unit_price)} per {unit} hai. Hum {_money(quantity)} {unit} ka order "
            f"turant release kar sakte hain agar aap ₹{_money(target)} per {unit} par "
            f"confirm karein — isse order par lagbhag ₹{_money(order_saving)} ki bachat hoti hai.\n\n"
            f"Payment {credit_days} din aur delivery {delivery_days} din hamare plan ke hisaab se "
            f"theek hai; delivery {deadline_text} tak chahiye. Freight ₹{_money(freight)} "
            f"par koi extra charge nahi hoga, yeh confirm kar dein.\n\n"
            f"Kripya 48 ghante ke andar revised rate bhej dein taaki PO same week issue ho sake. "
            f"GST {gst_percent}% invoice par hi apply hoga.\n\n"
            f"Dhanyavaad,\nProcurement Team · {buyer_org}"
        )
    else:
        body = (
            f"Dear {contact},\n\n"
            f"Thank you for your quotation against {code} for {item}. Your offer of "
            f"₹{_money(unit_price)} per {unit} is workable, and we would like to place an "
            f"order for {_money(quantity)} {unit}.\n\n"
            f"To release the purchase order this week, we need the rate at "
            f"₹{_money(target)} per {unit}; at that price the order saves us roughly "
            f"₹{_money(order_saving)}, which lets us commit the full quantity to you "
            f"rather than splitting it. Your {credit_days}-day credit terms work for us.\n\n"
            f"We need delivery on or before {deadline_text}; please confirm "
            f"{delivery_days} days is achievable and that freight of ₹{_money(freight)} "
            f"is firm with no additional charges. GST at {gst_percent}% will apply as quoted.\n\n"
            f"Kindly confirm the revised rate within 48 hours so we can issue the PO "
            f"in the current cycle.\n\n"
            f"Best regards,\nProcurement Team · {buyer_org}"
        )

    return NegotiationMessage(
        subject=_subject_for(rfq, tone_value),
        body=redact_competitor_names(body, []),
        tone=tone_value,
        target_price=target,
        used_mock=True,
    )


async def draft_counter_offer(
    *,
    rfq: Any,
    quote: Any,
    vendor: Any,
    organization: Any = None,
    tone: Tone | str = Tone.ENGLISH,
    benchmark_landed_cost: Decimal | None = None,
    rank: int = 1,
    other_vendor_names: list[str] | None = None,
) -> NegotiationMessage:
    """Draft one counter-offer, with a guaranteed non-leaking result."""
    tone_value = tone.value if isinstance(tone, Tone) else str(tone).upper()
    unit_price = Decimal(str(getattr(quote, "unit_price", 0) or 0))
    target = compute_target_price(unit_price, benchmark_landed_cost)
    fallback = fallback_counter_offer(
        rfq=rfq,
        quote=quote,
        vendor=vendor,
        organization=organization,
        tone=tone_value,
        benchmark_landed_cost=benchmark_landed_cost,
        rank=rank,
    )

    if is_mock_mode():
        return fallback

    try:
        result = await complete_json(
            system_prompt=NEGOTIATION_SYSTEM_PROMPT,
            user_prompt=negotiation_user_prompt(
                buyer_org=str(getattr(organization, "name", "Our company")),
                buyer_contact="Procurement",
                vendor_name=str(getattr(vendor, "company_name", "Vendor")),
                vendor_contact=str(getattr(vendor, "contact_name", "") or "Sir/Madam"),
                item_name=str(getattr(rfq, "item_name", "the item")),
                quantity=getattr(rfq, "quantity", ""),
                unit=str(getattr(rfq, "unit", "unit")),
                unit_price=unit_price,
                freight=getattr(quote, "freight_cost", 0),
                gst_percent=getattr(quote, "gst_percent", 18),
                credit_days=int(getattr(quote, "credit_days", 0) or 0),
                delivery_days=int(getattr(quote, "delivery_days", 0) or 0),
                deadline=str(getattr(rfq, "deadline", "") or ""),
                target_unit_price=target,
                tone=tone_value,
            ),
            schema_hint=NEGOTIATION_JSON_SCHEMA,
            mock_payload={
                "subject": fallback.subject,
                "body": fallback.body,
                "target_unit_price": float(target),
            },
        )
    except LLMError as exc:
        logger.warning("negotiation_llm_failed: %s", exc)
        return fallback

    payload = result.payload or {}
    body = str(payload.get("body") or fallback.body).strip()
    subject = str(payload.get("subject") or fallback.subject).strip()[:_MAX_SUBJECT]
    model_target = payload.get("target_unit_price")
    try:
        target_price = min(Decimal(str(model_target)), unit_price) if model_target else target
    except Exception:  # pragma: no cover - defensive
        target_price = target

    return NegotiationMessage(
        subject=subject or fallback.subject,
        body=redact_competitor_names(body, other_vendor_names or []),
        tone=tone_value,
        target_price=target_price,
        used_mock=False,
    )


__all__ = [
    "NegotiationMessage",
    "compute_target_price",
    "draft_counter_offer",
    "fallback_counter_offer",
    "redact_competitor_names",
]
