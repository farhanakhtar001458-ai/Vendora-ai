"""Prompt templates for quote parsing and negotiation drafting.

Kept separate from the engines so they can be tuned without touching logic, and
so the JSON schema contract is stated in exactly one place.
"""

from __future__ import annotations

from typing import Any

QUOTE_SCHEMA = """{
  "item_name": string | null,
  "quantity": number | null,
  "unit": string | null,
  "unit_price": number | null,          // per-unit price, excluding GST and freight
  "gst_percent": number | null,         // 0, 5, 12, 18, 28
  "freight_cost": number | null,        // total freight for the whole order, in INR
  "credit_days": integer | null,
  "delivery_days": integer | null,
  "validity_date": "YYYY-MM-DD" | null,
  "vendor_name": string | null,
  "notes": string | null
}"""

QUOTE_SYSTEM_PROMPT = (
    "You are Vendora's procurement data extraction engine. You read vendor "
    "quotations (email text, PDFs, spreadsheets, WhatsApp messages) written in "
    "English, Hindi or Hinglish, and return the commercial terms as strict JSON.\n\n"
    "Rules:\n"
    "1. Output JSON only — no prose, no markdown fences.\n"
    "2. unit_price is the price for ONE unit, excluding GST and freight. If the "
    "vendor quotes a lump sum, divide by the quantity.\n"
    "3. freight_cost is the TOTAL freight for the whole order, not per unit.\n"
    "4. Convert Indian formats: '72.50/kg', 'Rs 1,800', '1.8k' -> numbers.\n"
    "5. If a value is genuinely absent, return null. Never invent prices.\n"
    "6. gst_percent must be a number (18, not 'GST 18%').\n"
    "7. validity_date is the date until which the rate holds, ISO formatted."
)

NEGOTIATION_SYSTEM_PROMPT = (
    "You are Vendora's procurement negotiation assistant writing on behalf of a "
    "buyer organization in India. Draft a short, polite, leverage-backed "
    "counter-offer email/WhatsApp message to ONE vendor.\n\n"
    "Hard rules:\n"
    "1. NEVER mention or hint at other vendors, competing bids, or the number of "
    "bids received. No names, no ranks, no ranges attributed to others.\n"
    "2. Reference only this vendor's own quoted terms and the buyer's target.\n"
    "3. Be specific: a revised unit price, a delivery window, credit terms, and a "
    "response deadline (48 hours).\n"
    "4. Keep it under 160 words, warm and professional, no pressure tactics.\n"
    "5. For HINGLISH, write natural conversational Hindi-English (Devanagari is "
    "not required; Roman script is preferred) — respectful, business-like.\n"
    "6. Return JSON: {\"subject\": string, \"body\": string, \"target_unit_price\": number}."
)


def quote_user_prompt(
    *,
    item_name: str,
    quantity: Any,
    unit: str | None,
    deadline: str | None,
    target_budget: Any,
    vendor_name: str,
    source_kind: str,
    content: str,
) -> str:
    return (
        f"RFQ context\n"
        f"- Item: {item_name}\n"
        f"- Requested quantity: {quantity} {unit or ''}\n"
        f"- Delivery deadline: {deadline or 'not specified'}\n"
        f"- Target budget: {target_budget if target_budget is not None else 'not disclosed'}\n"
        f"- Vendor: {vendor_name}\n"
        f"- Source: {source_kind}\n\n"
        f"Vendor document text:\n\"\"\"\n{content[:12000]}\n\"\"\"\n\n"
        f"Extract the commercial terms as JSON."
    )


def negotiation_user_prompt(
    *,
    buyer_org: str,
    buyer_contact: str,
    vendor_name: str,
    vendor_contact: str,
    item_name: str,
    quantity: Any,
    unit: str,
    unit_price: Any,
    freight: Any,
    gst_percent: Any,
    credit_days: int,
    delivery_days: int,
    deadline: str,
    target_unit_price: Any,
    tone: str,
) -> str:
    return (
        f"Buyer organization: {buyer_org} (sign off as '{buyer_contact}, Procurement')\n"
        f"Vendor: {vendor_name} (contact: {vendor_contact})\n"
        f"Item: {item_name}\n"
        f"Quantity: {quantity} {unit}\n"
        f"Vendor's current offer: unit price {unit_price}, freight {freight}, "
        f"GST {gst_percent}%, credit {credit_days} days, delivery {delivery_days} days\n"
        f"Buyer's required delivery: on or before {deadline}\n"
        f"Buyer's target unit price: {target_unit_price}\n"
        f"Tone: {tone}\n\n"
        f"Write the counter-offer."
    )


__all__ = [
    "NEGOTIATION_SYSTEM_PROMPT",
    "QUOTE_SCHEMA",
    "QUOTE_SYSTEM_PROMPT",
    "negotiation_user_prompt",
    "quote_user_prompt",
]
