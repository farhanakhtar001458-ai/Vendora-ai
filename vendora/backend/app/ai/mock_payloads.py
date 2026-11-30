"""Deterministic, realistic Indian B2B vendor replies.

Used by `MOCK_AI` parsing, the negotiation fallback and the dev simulator so the
whole autonomous flow can be demoed offline with believable data.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class SampleReply:
    key: str
    label: str
    channel: str
    text: str
    unit_price: Decimal
    gst_percent: Decimal
    freight_cost: Decimal
    credit_days: int
    delivery_days: int
    anomalies: tuple[str, ...] = ()
    attachment_hint: str = "text"
    meta: dict[str, Any] = field(default_factory=dict)


SAMPLES: tuple[SampleReply, ...] = (
    SampleReply(
        key="steel-clean",
        label="Clean email quote · Shreeji Metals",
        channel="EMAIL",
        text=(
            "Subject: Quotation against VND-RFQ-2026-0001\n\n"
            "Dear Procurement Team,\n\n"
            "Thank you for your enquiry. Our best offer for MS Angle 50x50x5mm "
            "(IS 2062 E250A) is as follows:\n\n"
            "Rate: Rs. 72.50 per KG\n"
            "Quantity: 1200 KG\n"
            "GST: 18%\n"
            "Freight: Rs. 1,800 (delivered Pune)\n"
            "Payment: 15 days credit\n"
            "Delivery: 7 working days from PO date\n"
            "Validity: 21 days\n\n"
            "Mill test certificates will be provided with every dispatch.\n\n"
            "Regards,\nNikhil Patel\nShreeji Metals Pvt Ltd\nGSTIN 27AAACS1111A1Z2"
        ),
        unit_price=Decimal("72.50"),
        gst_percent=Decimal("18"),
        freight_cost=Decimal("1800"),
        credit_days=15,
        delivery_days=7,
    ),
    SampleReply(
        key="steel-messy",
        label="Messy WhatsApp quote · Deccan Steel",
        channel="WHATSAPP",
        text=(
            "hello sir 68.90/kg chalega ... freight 4600 tak lagega pune tak "
            "(truck full nahi hai isliye zyada) ... GST 18% ... "
            "payment 30 din ka credit de denge, delivery 11 din me pakka. "
            "rate 10 din tak valid hai. quantity 1200 kg confirm karo to today hi book kar dete hain"
        ),
        unit_price=Decimal("68.90"),
        gst_percent=Decimal("18"),
        freight_cost=Decimal("4600"),
        credit_days=30,
        delivery_days=11,
        anomalies=("HIGH_FREIGHT",),
    ),
    SampleReply(
        key="steel-missing-gst",
        label="Quote with wrong GST slab · Bharat Alloys",
        channel="EMAIL",
        text=(
            "Ref: VND-RFQ-2026-0001\n\n"
            "MS Angle 50x50x5 - Rate INR 79.00/KG\n"
            "Freight: INR 900\n"
            "Tax: 12% (as per our understanding)\n"
            "Credit: 21 days\n"
            "Delivery: 14 days\n"
            "Regards, Meera Deshpande, Bharat Alloys & Co"
        ),
        unit_price=Decimal("79.00"),
        gst_percent=Decimal("12"),
        freight_cost=Decimal("900"),
        credit_days=21,
        delivery_days=14,
        anomalies=("MISSING_GST", "DELIVERY_PAST_DEADLINE"),
    ),
    SampleReply(
        key="carton-clean",
        label="Structured table quote · PackWell Industries",
        channel="EMAIL",
        text=(
            "Vendor: PackWell Industries\n"
            "RFQ: VND-RFQ-2026-0002\n"
            "Item | Qty | Unit | Rate | GST | Freight | Credit | Delivery\n"
            "5-Ply Printed Export Carton 600x400x400mm | 8000 | NOS | 46.20 | 18 | 7500 | 45 days | 14 days\n"
            "Validity 30 days. Rates ex-works Chennai, freight to Pune included above."
        ),
        unit_price=Decimal("46.20"),
        gst_percent=Decimal("18"),
        freight_cost=Decimal("7500"),
        credit_days=45,
        delivery_days=14,
        attachment_hint="xlsx",
    ),
    SampleReply(
        key="carton-high-freight",
        label="Aggressive rate, heavy freight · EcoCarton",
        channel="WHATSAPP",
        text=(
            "EcoCarton Solutions here. 43.75 per carton de rahe hain (8000 nos), "
            "18% GST, but freight Pune delivery ka 62000 lagega kyunki 3 truck lagenge. "
            "Credit 30 days, delivery 16 din. Rate 15 din valid. "
            "Agar freight aap khud arrange karo to 12000 kam ho jayega."
        ),
        unit_price=Decimal("43.75"),
        gst_percent=Decimal("18"),
        freight_cost=Decimal("62000"),
        credit_days=30,
        delivery_days=16,
        anomalies=("HIGH_FREIGHT",),
    ),
    SampleReply(
        key="carton-premium",
        label="Premium offer, longer credit · Precision Packaging",
        channel="EMAIL",
        text=(
            "Dear Sir/Madam,\n\n"
            "For 8000 nos of 5-ply printed export cartons we quote Rs 49.80 per carton. "
            "GST 18% extra. Freight Rs 11,000 included. We can offer 60 days credit "
            "and delivery in 12 days. Our cartons are ISTA-3A certified.\n\n"
            "Warm regards,\nAnita Kulkarni"
        ),
        unit_price=Decimal("49.80"),
        gst_percent=Decimal("18"),
        freight_cost=Decimal("11000"),
        credit_days=60,
        delivery_days=12,
    ),
)


def sample_by_key(key: str) -> SampleReply:
    for sample in SAMPLES:
        if sample.key == key:
            return sample
    return SAMPLES[0]


def samples_for_item(item_name: str) -> list[SampleReply]:
    """Return the mock replies that plausibly answer a given RFQ item."""
    lowered = (item_name or "").lower()
    if "carton" in lowered or "box" in lowered or "pack" in lowered:
        return [s for s in SAMPLES if s.key.startswith("carton")]
    return [s for s in SAMPLES if s.key.startswith("steel")]


# --------------------------------------------------------------------------- #
# Per-vendor variation
#
# Every vendor replying with byte-identical text produces identical prices — a
# tie in the comparison matrix and an implausible demo. Replies are therefore
# varied deterministically per (vendor, RFQ) so each simulation differs while
# staying reproducible for tests.
# --------------------------------------------------------------------------- #

_RATE_FACTORS: tuple[Decimal, ...] = (
    Decimal("0.955"),
    Decimal("0.985"),
    Decimal("1.000"),
    Decimal("1.030"),
    Decimal("1.062"),
    Decimal("1.095"),
)
_FREIGHT_FACTORS: tuple[Decimal, ...] = (
    Decimal("0.80"),
    Decimal("1.00"),
    Decimal("1.25"),
    Decimal("0.90"),
    Decimal("1.45"),
    Decimal("1.10"),
)
_DELIVERY_SHIFTS: tuple[int, ...] = (0, 2, 3, 1, 5, -1)
_CREDIT_SHIFTS: tuple[int, ...] = (0, 30, 15, -5, 45, 7)


def _variance_index(seed: str, modulo: int) -> int:
    """Stable index derived from a string (SHA-256, so no per-process hash seed)."""
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % modulo


def vendor_variation(seed: str) -> dict[str, Any]:
    """Deterministic multipliers that make one vendor's reply distinct."""
    index = _variance_index(seed, len(_RATE_FACTORS))
    return {
        "rate_factor": _RATE_FACTORS[index],
        "freight_factor": _FREIGHT_FACTORS[index],
        "delivery_shift": _DELIVERY_SHIFTS[index],
        "credit_shift": _CREDIT_SHIFTS[index],
        "variant": index,
    }


def _money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01')):,}"


def customise_reply(sample: SampleReply, *, vendor_name: str, signature: str = "") -> SampleReply:
    """Re-render a sample reply as if that specific vendor had written it.

    Prices, freight, credit and delivery shift by a deterministic factor so the
    comparison matrix shows a real spread; the wording keeps the ambiguities
    (missing GST, vague units, Hinglish) that make parsing interesting.
    """
    from dataclasses import replace

    seed = f"{vendor_name}|{sample.key}|{signature}"
    variation = vendor_variation(seed)
    # A small per-vendor jitter keeps two vendors from landing on the exact same
    # rate when they pick the same base sample (rounding to 5 paise exposes ties).
    jitter = Decimal(_variance_index(seed + "|jitter", 81) - 40) / Decimal("10000")
    unit_price = (sample.unit_price * (variation["rate_factor"] + jitter)).quantize(Decimal("0.05"))
    freight = (sample.freight_cost * variation["freight_factor"]).quantize(Decimal("1"))
    delivery = max(2, sample.delivery_days + variation["delivery_shift"])
    credit = max(0, sample.credit_days + variation["credit_shift"])

    text = sample.text
    text = text.replace(_money(sample.unit_price), _money(unit_price))
    text = text.replace(f"{sample.unit_price:,.2f}", _money(unit_price))
    if sample.freight_cost:
        text = text.replace(f"{sample.freight_cost:,.0f}", f"{freight:,.0f}")
        text = text.replace(f"{int(sample.freight_cost)}", f"{int(freight)}")
    text = text.replace(f"{sample.delivery_days} working days", f"{delivery} working days")
    text = text.replace(f"{sample.delivery_days} days", f"{delivery} days")
    text = text.replace(f"{sample.delivery_days} din", f"{delivery} din")
    text = text.replace(f"{sample.credit_days} days credit", f"{credit} days credit")
    text = text.replace(f"{sample.credit_days}-day credit", f"{credit}-day credit")
    text = text.replace(f"{sample.credit_days} din", f"{credit} din")

    return replace(
        sample,
        key=f"{sample.key}-{variation['variant']}",
        text=text,
        unit_price=unit_price,
        freight_cost=freight,
        delivery_days=delivery,
        credit_days=credit,
    )


def reply_for_vendor(
    item_name: str, *, vendor_name: str, tone: str = "easy", signature: str = ""
) -> SampleReply:
    """Pick the base sample for the item/tone, then customise it for the vendor."""
    pool = samples_for_item(item_name)
    if tone == "messy":
        candidates = [sample for sample in pool if "messy" in sample.key]
    else:
        candidates = [sample for sample in pool if "messy" not in sample.key and "missing" not in sample.key]
    chosen = candidates or pool
    sample = chosen[_variance_index(f"{vendor_name}|sample|{signature}", len(chosen))]
    return customise_reply(sample, vendor_name=vendor_name, signature=signature)


def rotation_for_item(item_name: str, offset: int) -> SampleReply:
    pool = samples_for_item(item_name)
    return pool[offset % len(pool)]


def public_catalogue() -> list[dict[str, Any]]:
    """Safe listing for `GET /api/v1/dev/sample-quotes`."""
    return [
        {
            "label": sample.label,
            "channel": sample.channel,
            "text": sample.text,
            "attachment_hint": sample.attachment_hint,
        }
        for sample in SAMPLES
    ]


def mock_parsed_json(item_name: str, vendor_name: str, index: int = 0) -> dict[str, Any]:
    """Deterministic structured quote used when `MOCK_AI=true`."""
    sample = rotation_for_item(item_name, index)
    return {
        "item_name": item_name,
        "quantity": None,
        "unit": None,
        "unit_price": float(sample.unit_price),
        "gst_percent": float(sample.gst_percent),
        "freight_cost": float(sample.freight_cost),
        "credit_days": sample.credit_days,
        "delivery_days": sample.delivery_days,
        "validity_date": None,
        "vendor_name": vendor_name,
        "notes": f"Mock parse derived from sample '{sample.key}'",
    }


__all__ = [
    "SAMPLES",
    "SampleReply",
    "customise_reply",
    "mock_parsed_json",
    "public_catalogue",
    "reply_for_vendor",
    "rotation_for_item",
    "sample_by_key",
    "samples_for_item",
    "vendor_variation",
]
