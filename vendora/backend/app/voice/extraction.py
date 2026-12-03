"""Quotation fact extraction, consent and decision detection from spoken text.

Design rules (they are product requirements, not preferences):

* **Never invent a value.** A field is only filled when the vendor's own words support
  it, and the supporting snippet is stored as evidence. Anything the vendor did not
  state stays ``None`` and is reported as "Not Provided".
* **"Free delivery" is a stated zero**, not an assumption: it is recorded as
  ``freight_cost = 0`` with the vendor's words as evidence. Silence is never zero.
* The deterministic regex layer handles English, Hindi and Hinglish. The optional LLM
  layer may only add fields whose evidence snippet literally occurs in the transcript.

The module is pure (no database, no network) apart from the optional LLM assist.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from app.ai.llm_client import LLMError, complete_json, is_mock_mode

logger = logging.getLogger("vendora.voice.extraction")

# --------------------------------------------------------------------------- #
# Field catalogue
# --------------------------------------------------------------------------- #

#: Every field the AI tries to capture, in the order it asks for them.
QUOTATION_FIELDS: tuple[str, ...] = (
    "unit_price",
    "quantity",
    "gst_percent",
    "freight_cost",
    "other_charges",
    "delivery_days",
    "warranty_months",
    "payment_terms",
    "moq",
    "certification",
    "negotiable",
    "bulk_discount_available",
    "bulk_discount_details",
    "taxes_included",
    "total_price",
)

#: Fields whose absence is reported as "Not Provided" (everything except the derived
#: total and free-text details).
REPORTED_FIELDS: tuple[str, ...] = (
    "unit_price",
    "quantity",
    "gst_percent",
    "freight_cost",
    "other_charges",
    "delivery_days",
    "warranty_months",
    "payment_terms",
    "moq",
    "certification",
    "negotiable",
    "bulk_discount_available",
    "taxes_included",
)

FIELD_LABELS: dict[str, str] = {
    "unit_price": "unit price",
    "quantity": "quantity",
    "gst_percent": "GST %",
    "freight_cost": "freight / delivery cost",
    "other_charges": "other charges",
    "delivery_days": "delivery time",
    "warranty_months": "warranty",
    "payment_terms": "payment terms",
    "moq": "minimum order quantity",
    "certification": "certification",
    "negotiable": "negotiability",
    "bulk_discount_available": "bulk discount",
    "bulk_discount_details": "bulk discount details",
    "taxes_included": "taxes included",
    "total_price": "total price",
}

NUMERIC_FIELDS = {
    "unit_price",
    "quantity",
    "gst_percent",
    "freight_cost",
    "other_charges",
    "delivery_days",
    "warranty_months",
    "moq",
    "total_price",
}
BOOLEAN_FIELDS = {"negotiable", "bulk_discount_available", "taxes_included"}

# --------------------------------------------------------------------------- #
# Numbers
# --------------------------------------------------------------------------- #

_WORD_NUMBERS: dict[str, int] = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "four": 4,
    "paanch": 5, "panch": 5, "five": 5, "che": 6, "six": 6, "saat": 7, "seven": 7,
    "aath": 8, "eight": 8, "nau": 9, "nine": 9, "das": 10, "ten": 10, "gyarah": 11,
    "eleven": 11, "barah": 12, "twelve": 12, "bees": 20, "twenty": 20, "tees": 30,
    "thirty": 30, "chalis": 40, "forty": 40, "pachas": 50, "fifty": 50,
    "sau": 100, "hundred": 100,
}
_SCALES: dict[str, Decimal] = {
    "lakh": Decimal("100000"), "lakhs": Decimal("100000"), "lac": Decimal("100000"),
    "crore": Decimal("10000000"), "crores": Decimal("10000000"),
    "hazaar": Decimal("1000"), "hazar": Decimal("1000"),
    "thousand": Decimal("1000"), "thousands": Decimal("1000"),
}

_NUM_TOKEN = r"(?P<num>\d[\d,]*(?:\.\d+)?|" + "|".join(sorted(_WORD_NUMBERS, key=len, reverse=True)) + r")"
_SCALE_TOKEN = r"(?:\s*(?P<scale>lakh|lakhs|lac|crore|crores|hazaar|hazar|thousand|thousands))?"
_CCY = r"(?:rs\.?|inr|₹|rupees?)"
_UNIT_TOKEN = r"(?P<unit>units?|pieces?|pcs|nos|numbers?|kg|kgm|mt|tonnes?|tons?|boxes|box|sets?|items?|nag|adad)?"


def _to_decimal(token: str | None, scale: str | None = None) -> Decimal | None:
    if not token:
        return None
    raw = token.strip().lower().replace(",", "")
    if raw in _WORD_NUMBERS:
        value = Decimal(_WORD_NUMBERS[raw])
    else:
        try:
            value = Decimal(raw)
        except InvalidOperation:
            return None
    if scale:
        value *= _SCALES.get(scale.strip().lower(), Decimal("1"))
    return value


# --------------------------------------------------------------------------- #
# Patterns (ordered; earlier matches mask the text for later ones)
# --------------------------------------------------------------------------- #

_TOTAL_RES = (
    re.compile(
        rf"(?:total(?:\s+cost|\s+amount|\s+price)?|kul(?:\s+raqam)?|grand\s+total)\s*(?:is|hai|hain|:|-)?\s*(?:{_CCY})?\s*{_NUM_TOKEN}{_SCALE_TOKEN}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"{_NUM_TOKEN}{_SCALE_TOKEN}\s*(?:{_CCY})?\s*(?:total|kul(?:\s+raqam)?)",
        re.IGNORECASE,
    ),
)
_FREIGHT_RES = (
    re.compile(
        rf"(?:freight|transport(?:ation)?|delivery\s+charges?|shipping|transport\s+charges?)\s*(?:is|hai|:|cost|charges?|of|ka|ke)?\s*(?:{_CCY})?\s*{_NUM_TOKEN}{_SCALE_TOKEN}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?:{_CCY})\s*{_NUM_TOKEN}{_SCALE_TOKEN}\s*(?:freight|transport|delivery\s+charges?|shipping)",
        re.IGNORECASE,
    ),
)
_FREE_DELIVERY_RE = re.compile(
    r"(?:free\s+(?:delivery|shipping|transport|home\s+delivery)|delivery\s+(?:is\s+)?free|shipping\s+free|transport\s+free|no\s+(?:delivery|freight|transport)\s+charges?)",
    re.IGNORECASE,
)
_OTHER_RE = re.compile(
    rf"(?P<kind>packing|packaging|handling|installation|loading|unloading|insurance|labou?r)\s*(?:charges?|cost|fees?)?\s*(?:is|hai|:|of|ka|ke)?\s*(?:{_CCY})?\s*{_NUM_TOKEN}{_SCALE_TOKEN}",
    re.IGNORECASE,
)
_PRICE_RES = (
    re.compile(
        rf"{_CCY}\s*{_NUM_TOKEN}{_SCALE_TOKEN}\s*(?:rupees?)?\s*(?:per|/|prati|each|ek)\s*{_UNIT_TOKEN}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"{_NUM_TOKEN}{_SCALE_TOKEN}\s*{_CCY}\s*(?:per|/|prati|each|ek)\s*{_UNIT_TOKEN}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?:unit\s+price|price|rate|daam|dam|keemat|kimat|bhav)\s*(?:is|hai|hain|:|-)?\s*(?:{_CCY})?\s*{_NUM_TOKEN}{_SCALE_TOKEN}",
        re.IGNORECASE,
    ),
)
_GST_RES = (
    re.compile(r"gst\s*(?:is|hai|:|@)?\s*(\d{1,2}(?:\.\d+)?)\s*%", re.IGNORECASE),
    re.compile(r"(\d{1,2}(?:\.\d+)?)\s*%\s*(?:gst|tax)", re.IGNORECASE),
)
_MOQ_RE = re.compile(
    rf"(?:moq|minimum\s+order(?:\s+quantity)?|min(?:imum)?\.?\s+order(?:\s+quantity)?|minimum\s+quantity)\s*(?:is|hai|:|of|ka|ki)?\s*{_NUM_TOKEN}",
    re.IGNORECASE,
)
_QTY_RES = (
    # A unit is mandatory here so "7 days" is never read as a quantity.
    re.compile(
        rf"{_NUM_TOKEN}\s*(?P<unit>units?|pieces?|pcs|nos|numbers?|kg|kgm|mt|tonnes?|tons?|boxes|box|sets?|items?|nag|adad)(?![\w])",
        re.IGNORECASE,
    ),
    re.compile(rf"(?:quantity|qty|matra)\s*(?:is|hai|:)?\s*{_NUM_TOKEN}", re.IGNORECASE),
)
_CREDIT_RES = (
    re.compile(
        rf"{_NUM_TOKEN}\s*(?:days?|din)\s*(?:ka|ki|ke)?\s*(?:credit|payment|udhaar|udhari|khata)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?:credit|payment|udhaar|udhari)\s*(?:is|hai|:|of|for|ka|ki)?\s*{_NUM_TOKEN}\s*(?:days?|din)",
        re.IGNORECASE,
    ),
)
_ADVANCE_RE = re.compile(
    rf"{_NUM_TOKEN}\s*%?\s*(?:advance|advance\s+payment|peshgi|token)", re.IGNORECASE
)
_COD_RE = re.compile(
    r"\b(?:cash\s+on\s+delivery|cod|payment\s+on\s+delivery|delivery\s+par\s+payment)\b", re.IGNORECASE
)
_DELIVERY_RES = (
    re.compile(
        rf"(?:deliver(?:y|ed)?|dispatch(?:ed)?|ship(?:ment|ped)?|supply|mil(?:ega|egi)?|aa(?:yega|yegi)?)\s*(?:will\s+take|takes?|taking|around|approx(?:imately)?|about|lagenge|lagta|hai)?\s*(?:within|in|after|mein|main|andar)?\s*{_NUM_TOKEN}\s*(?P<period>days?|din|weeks?|hafte?|hafto|working\s+days?)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?:within|andar|mein|main)\s*{_NUM_TOKEN}\s*(?P<period>days?|din|weeks?|hafte?)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?:take|takes|will\s+take|taking|lagenge|lagta|poora|complete)\s*{_NUM_TOKEN}\s*(?P<period>days?|din|weeks?|hafte?)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"{_NUM_TOKEN}\s*(?P<period>days?|din|weeks?|hafte?)\s*(?:mein|main|within|baad)\s*(?:deliver|dispatch|supply|mil|aa)",
        re.IGNORECASE,
    ),
)
_RELATIVE_DELIVERY = (
    (re.compile(r"\b(?:kal|tomorrow)\b", re.IGNORECASE), 1),
    (re.compile(r"\b(?:parso|day\s+after\s+tomorrow)\b", re.IGNORECASE), 2),
    (re.compile(r"\b(?:next\s+week|agle\s+hafte|agle\s+haftay)\b", re.IGNORECASE), 7),
)
_WARRANTY_RES = (
    re.compile(
        rf"{_NUM_TOKEN}\s*(?P<period>months?|mahine|mahina|years?|saal|sal)\s*(?:ki|ka|ke)?\s*(?:warranty|guarantee|waranti)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?:warranty|guarantee|waranti)\s*(?:is|hai|hain|:|of|for|ka|ki)?\s*{_NUM_TOKEN}\s*(?P<period>months?|mahine|mahina|years?|saal|sal)",
        re.IGNORECASE,
    ),
)
_NO_WARRANTY_RE = re.compile(
    r"(?:no|nahi|koi|bina)\s+(?:warranty|guarantee|waranti)", re.IGNORECASE
)
_CERT_RE = re.compile(
    r"(?<![\w])(?:iso\s?\d{4,5}(?:[-:]\d{4})?|bis|isi|ce|rohs|fssai|msme|udyam)(?![\w])",
    re.IGNORECASE,
)
_NEGOTIABLE_YES_RE = re.compile(
    r"(?:negotiable|negotiate|thoda\s+kam|kam\s+ho\s+sakta|reduce\s+kar|can\s+reduce|flexible|discuss\s+kar|baat\s+kar\s+sakte|margin)",
    re.IGNORECASE,
)
_NEGOTIABLE_NO_RE = re.compile(
    r"(?:non[-\s]?negotiable|not\s+negotiable|fixed\s+price|final\s+price|no\s+negotiation|nahi\s+hoga|fixed\s+rate)",
    re.IGNORECASE,
)
_BULK_YES_RE = re.compile(
    r"(?:bulk\s+discount|volume\s+discount|quantity\s+discount|bulk\s+rate|wholesale\s+rate|bulk\s+mein|zyada\s+lene\s+par|more\s+quantity)",
    re.IGNORECASE,
)
_BULK_NO_RE = re.compile(
    r"(?:no\s+discount|discount\s+nahi|koi\s+discount\s+nahi|without\s+discount)", re.IGNORECASE
)
_TAX_INCLUDED_RE = re.compile(
    r"(?:inclusive\s+of\s+(?:gst|tax(?:es)?)|(?:gst|tax(?:es)?)\s+(?:is\s+)?included|including\s+(?:gst|tax(?:es)?)|tax\s+paid|with\s+gst)",
    re.IGNORECASE,
)
_TAX_EXCLUDED_RE = re.compile(
    r"(?:plus\s+gst|gst\s+extra|exclusive\s+of\s+(?:gst|tax(?:es)?)|(?:gst|tax(?:es)?)\s+(?:will\s+be\s+)?(?:charged\s+)?(?:extra|separate|alag)|gst\s+alag|without\s+gst)",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# Consent / decision / refusal
# --------------------------------------------------------------------------- #

_YES_RE = re.compile(
    r"(?<![\w])(?:yes|yeah|yep|haan|ha|ji|ok|okay|sure|agree|agreed|allowed|allow|kar\s+sakte|kijiye|karo|manzoor|theek\s+hai|thik\s+hai|sahi\s+hai|chaliye|go\s+ahead|proceed|record\s+kar)(?![\w])",
    re.IGNORECASE,
)
_NO_RE = re.compile(
    r"(?<![\w])(?:no|nahi|na|don't|do\s+not|not\s+allowed|mat\s+karo|mat\s+kijiye|manzoor\s+nahi|disagree|refuse|record\s+mat)(?![\w])",
    re.IGNORECASE,
)
_APPROVE_RE = re.compile(
    r"(?<![\w])(?:approve|approved|approval|yes|haan|ha|ji|ok|okay|connect|join|proceed|go\s+ahead|kar\s+do|kardo|manzoor|sahi\s+hai|theek\s+hai|thik\s+hai|done|confirm|confirmed|join\s+kar|connect\s+kar|baat\s+karwa)(?![\w])",
    re.IGNORECASE,
)
_DECLINE_RE = re.compile(
    r"(?<![\w])(?:no|nahi|na|decline|declined|reject|rejected|cancel|mat\s+karo|mat\s+kijiye|not\s+interested|don't\s+connect|do\s+not\s+connect|stop|band\s+karo)(?![\w])",
    re.IGNORECASE,
)
_LATER_RE = re.compile(
    r"(?:later|baad\s+mein|baad\s+me|call\s+later|call\s+back|callback|another\s+time|dusri\s+baar|phir\s+kabhi|abhi\s+nahi|not\s+now|next\s+time)",
    re.IGNORECASE,
)
_REFUSAL_RE = re.compile(
    r"(?:not\s+interested|no\s+interest|don't\s+call|do\s+not\s+call|band\s+karo|phone\s+rakho|nahi\s+baat|wrong\s+number|galat\s+number|remove\s+my\s+number)",
    re.IGNORECASE,
)
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_HINGLISH_WORDS = re.compile(
    r"(?<![\w])(?:hai|hain|nahi|kya|aap|main|mein|aur|ka|ki|ke|liye|kripya|dhanyavaad|namaste|bhai|ji|rate|daam|kitna|kitne|kal|parso|haan|theek|thik|chahiye|karenge|karega|karegi)(?![\w])",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- #
# Results
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class ExtractionResult:
    """Fields supported by the text, with the evidence snippet for each."""

    fields: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, str] = field(default_factory=dict)
    confidence: dict[str, float] = field(default_factory=dict)

    def merge(self, other: ExtractionResult) -> ExtractionResult:
        """Add fields from `other` that this result does not already have."""
        for key, value in other.fields.items():
            if key not in self.fields:
                self.fields[key] = value
                self.evidence[key] = other.evidence.get(key, "")
                self.confidence[key] = other.confidence.get(key, 0.5)
        return self

    @property
    def overall_confidence(self) -> float:
        if not self.confidence:
            return 0.0
        return round(sum(self.confidence.values()) / len(self.confidence), 3)

    def as_dict(self) -> dict[str, Any]:
        return {
            "fields": dict(self.fields),
            "evidence": dict(self.evidence),
            "confidence": dict(self.confidence),
            "overall_confidence": self.overall_confidence,
        }


def _blank(text: str, start: int, end: int) -> str:
    return text[:start] + " " * (end - start) + text[end:]


def _add(result: ExtractionResult, name: str, value: Any, evidence: str, confidence: float) -> None:
    if name in result.fields:
        return
    result.fields[name] = value
    result.evidence[name] = " ".join(evidence.split())[:240]
    result.confidence[name] = confidence


def _first(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    return pattern.search(text)


def _sentence_window(text: str, start: int, end: int, *, limit: int = 200) -> str:
    """The sentence (or a bounded window) around a match — used for free-text details."""
    left = max(text.rfind(".", 0, start), text.rfind("।", 0, start), text.rfind("\n", 0, start)) + 1
    right = len(text)
    for sep in (".", "।", "\n"):
        found = text.find(sep, end)
        if found != -1:
            right = min(right, found + 1)
    window = text[left:right].strip()
    if len(window) > limit:
        window = window[:limit]
    return window or text[start:end]


# --------------------------------------------------------------------------- #
# Deterministic extraction
# --------------------------------------------------------------------------- #


def extract_fields(text: str) -> ExtractionResult:
    """Extract every quotation fact the text supports (English / Hindi / Hinglish)."""
    result = ExtractionResult()
    if not text or not text.strip():
        return result
    working = text

    # Total (masked first so "total 50,000" is never mistaken for a unit price).
    match = next((found for pattern in _TOTAL_RES if (found := pattern.search(working))), None)
    if match:
        value = _to_decimal(match.group("num"), match.group("scale"))
        if value is not None:
            _add(result, "total_price", value, text[match.start() : match.end()], 0.9)
        working = _blank(working, match.start(), match.end())

    # Freight / delivery cost.
    match = next((found for pattern in _FREIGHT_RES if (found := pattern.search(working))), None)
    if match:
        value = _to_decimal(match.group("num"), match.group("scale"))
        if value is not None:
            _add(result, "freight_cost", value, text[match.start() : match.end()], 0.9)
        working = _blank(working, match.start(), match.end())
    else:
        match = _first(_FREE_DELIVERY_RE, working)
        if match:
            # A stated zero — the vendor said delivery is free.
            _add(result, "freight_cost", Decimal("0"), text[match.start() : match.end()], 0.9)
            working = _blank(working, match.start(), match.end())

    # Other charges (packing, handling, installation…).
    match = _first(_OTHER_RE, working)
    if match:
        value = _to_decimal(match.group("num"), match.group("scale"))
        if value is not None:
            _add(result, "other_charges", value, text[match.start() : match.end()], 0.85)
            _add(result, "other_charges_description", match.group("kind").lower(), text[match.start() : match.end()], 0.85)
        working = _blank(working, match.start(), match.end())

    # Unit price.
    for pattern in _PRICE_RES:
        match = _first(pattern, working)
        if not match:
            continue
        value = _to_decimal(match.group("num"), match.group("scale"))
        if value is not None:
            confidence = 0.95 if pattern is not _PRICE_RES[2] else 0.8
            _add(result, "unit_price", value, text[match.start() : match.end()], confidence)
            unit = match.groupdict().get("unit")
            if unit:
                _add(result, "unit", unit.lower(), text[match.start() : match.end()], 0.8)
        working = _blank(working, match.start(), match.end())
        break

    # GST percentage.
    for pattern in _GST_RES:
        match = _first(pattern, working)
        if match:
            _add(result, "gst_percent", Decimal(match.group(1)), text[match.start() : match.end()], 0.95)
            working = _blank(working, match.start(), match.end())
            break

    # MOQ before quantity so "minimum order 500 pieces" is not read as the order quantity.
    match = _first(_MOQ_RE, working)
    if match:
        value = _to_decimal(match.group("num"))
        if value is not None:
            _add(result, "moq", value, text[match.start() : match.end()], 0.9)
        working = _blank(working, match.start(), match.end())

    # Quantity.
    for pattern in _QTY_RES:
        match = _first(pattern, working)
        if not match:
            continue
        value = _to_decimal(match.group("num"))
        if value is not None and value > 0:
            _add(result, "quantity", value, text[match.start() : match.end()], 0.85)
            unit = match.groupdict().get("unit")
            if unit and "unit" not in result.fields:
                _add(result, "unit", unit.lower(), text[match.start() : match.end()], 0.75)
        working = _blank(working, match.start(), match.end())
        break

    # Payment terms / credit days.
    match = _first(_COD_RE, working)
    if match:
        _add(result, "payment_terms", "Cash on delivery", text[match.start() : match.end()], 0.9)
        working = _blank(working, match.start(), match.end())
    else:
        match = _first(_ADVANCE_RE, working)
        if match:
            value = _to_decimal(match.group("num"))
            if value is not None:
                _add(result, "payment_terms", f"{value.normalize():f}% advance", text[match.start() : match.end()], 0.85)
            working = _blank(working, match.start(), match.end())
    for pattern in _CREDIT_RES:
        match = _first(pattern, working)
        if not match:
            continue
        value = _to_decimal(match.group("num"))
        if value is not None:
            _add(result, "credit_days", int(value), text[match.start() : match.end()], 0.9)
            if "payment_terms" not in result.fields:
                _add(result, "payment_terms", f"{int(value)} days credit", text[match.start() : match.end()], 0.9)
        working = _blank(working, match.start(), match.end())
        break

    # Delivery time.
    for pattern in _DELIVERY_RES:
        match = _first(pattern, working)
        if not match:
            continue
        value = _to_decimal(match.group("num"))
        if value is not None:
            period = (match.group("period") or "").lower()
            days = int(value) * 7 if period.startswith(("week", "haft")) else int(value)
            _add(result, "delivery_days", days, text[match.start() : match.end()], 0.9)
        working = _blank(working, match.start(), match.end())
        break
    if "delivery_days" not in result.fields:
        for pattern, days in _RELATIVE_DELIVERY:
            match = _first(pattern, working)
            if match:
                _add(result, "delivery_days", days, text[match.start() : match.end()], 0.7)
                break

    # Warranty.
    match = _first(_NO_WARRANTY_RE, working)
    if match:
        _add(result, "warranty_months", 0, text[match.start() : match.end()], 0.9)
        working = _blank(working, match.start(), match.end())
    else:
        for pattern in _WARRANTY_RES:
            match = _first(pattern, working)
            if not match:
                continue
            value = _to_decimal(match.group("num"))
            if value is not None:
                period = (match.group("period") or "").lower()
                months = int(value) * 12 if period.startswith(("year", "saal", "sal")) else int(value)
                _add(result, "warranty_months", months, text[match.start() : match.end()], 0.9)
            working = _blank(working, match.start(), match.end())
            break

    # Certification.
    certs: list[str] = []
    first_span: tuple[int, int] | None = None
    for match in _CERT_RE.finditer(working):
        token = " ".join(match.group(0).upper().split())
        if token not in certs:
            certs.append(token)
            first_span = first_span or match.span()
    if certs and first_span:
        _add(result, "certification", ", ".join(certs), text[first_span[0] : first_span[1]], 0.85)

    # Negotiability.
    match = _first(_NEGOTIABLE_NO_RE, working)
    if match:
        _add(result, "negotiable", False, text[match.start() : match.end()], 0.85)
    else:
        match = _first(_NEGOTIABLE_YES_RE, working)
        if match:
            _add(result, "negotiable", True, text[match.start() : match.end()], 0.8)

    # Bulk discount.
    match = _first(_BULK_NO_RE, working)
    if match:
        _add(result, "bulk_discount_available", False, text[match.start() : match.end()], 0.85)
    else:
        match = _first(_BULK_YES_RE, working)
        if match:
            _add(result, "bulk_discount_available", True, text[match.start() : match.end()], 0.8)
            window = _sentence_window(text, match.start(), match.end())
            _add(result, "bulk_discount_details", " ".join(window.split()), window, 0.6)

    # Taxes included?
    match = _first(_TAX_EXCLUDED_RE, working)
    if match:
        _add(result, "taxes_included", False, text[match.start() : match.end()], 0.85)
    else:
        match = _first(_TAX_INCLUDED_RE, working)
        if match:
            _add(result, "taxes_included", True, text[match.start() : match.end()], 0.85)

    return result


# --------------------------------------------------------------------------- #
# Optional LLM assist (only fills fields backed by a literal evidence snippet)
# --------------------------------------------------------------------------- #

_LLM_SYSTEM = (
    "You extract procurement quotation facts from a vendor's spoken words (English, Hindi or "
    "Hinglish). Extract ONLY what the vendor stated. Never guess, never infer, never default "
    "to zero. For every field you return, copy the exact words from the transcript as evidence. "
    "If a field was not stated, omit it."
)
_LLM_SCHEMA = (
    '{"fields": {"<field>": <value>}, "evidence": {"<field>": "<exact words from the text>"}} '
    "Allowed fields: " + ", ".join(QUOTATION_FIELDS) + ". "
    "Numeric fields are plain numbers (unit_price, quantity, gst_percent, freight_cost, "
    "other_charges, total_price, moq, delivery_days, warranty_months); negotiable, "
    "bulk_discount_available and taxes_included are booleans; certification, payment_terms and "
    "bulk_discount_details are strings."
)


def _evidence_supported(name: str, value: Any, evidence: str, text: str) -> bool:
    """True when `evidence` occurs in `text` and the value is consistent with it."""
    if not evidence or not isinstance(evidence, str):
        return False
    haystack = " ".join(text.lower().split())
    needle = " ".join(evidence.lower().split())
    if needle not in haystack:
        return False
    if name in NUMERIC_FIELDS:
        digits = "".join(ch for ch in str(value).rstrip("0").rstrip(".") if ch.isdigit() or ch == ".")
        return bool(digits) and (digits in haystack.replace(",", "") or str(value) in haystack)
    if name in BOOLEAN_FIELDS:
        return isinstance(value, bool)
    return isinstance(value, str) and bool(value.strip())


async def extract_fields_ai(text: str, base: ExtractionResult | None = None) -> ExtractionResult:
    """Deterministic extraction plus an LLM pass that may only add evidenced fields."""
    result = base or extract_fields(text)
    if is_mock_mode() or not text.strip():
        return result
    try:
        completion = await complete_json(
            system_prompt=_LLM_SYSTEM,
            user_prompt=f"Vendor statement:\n{text[:4000]}",
            schema_hint=_LLM_SCHEMA,
            mock_payload={"fields": {}, "evidence": {}},
        )
    except LLMError as exc:
        logger.warning("voice_extraction_llm_failed: %s", exc)
        return result
    payload = completion.payload or {}
    fields = payload.get("fields") if isinstance(payload.get("fields"), dict) else {}
    evidence = payload.get("evidence") if isinstance(payload.get("evidence"), dict) else {}
    for name, value in fields.items():
        if name not in QUOTATION_FIELDS or name in result.fields:
            continue
        snippet = str(evidence.get(name, ""))
        if not _evidence_supported(name, value, snippet, text):
            logger.info("voice_extraction_rejected field=%s reason=evidence_not_in_transcript", name)
            continue
        if name in NUMERIC_FIELDS:
            parsed = _to_decimal(str(value))
            if parsed is None:
                continue
            value = int(parsed) if name in {"delivery_days", "warranty_months"} else parsed
        _add(result, name, value, snippet, 0.7)
    return result


# --------------------------------------------------------------------------- #
# Intent helpers
# --------------------------------------------------------------------------- #


def detect_consent(text: str) -> bool | None:
    """True / False when the speaker clearly grants or refuses; None when unclear."""
    if not text:
        return None
    yes = bool(_YES_RE.search(text))
    no = bool(_NO_RE.search(text))
    if yes and not no:
        return True
    if no and not yes:
        return False
    return None


#: Clause boundaries: a negation only cancels an approval inside its own clause.
_CLAUSE_SPLIT_RE = re.compile(r"[,.;!?]+|\bbut\b", re.IGNORECASE)
_NEGATION_RE = re.compile(
    r"(?<![\w])(?:no|not|never|nahi|mat|don'?t|dont|do\s+not|doesn'?t|didn'?t|isn'?t|won'?t|"
    r"cannot|can'?t)(?![\w])",
    re.IGNORECASE,
)
#: Hindi negations that follow the verb ("connect mat karo", "manzoor nahi").
_NEGATION_AFTER_RE = re.compile(r"^\s*(?:nahi|mat)\b", re.IGNORECASE)
#: Idioms where "no" is not a refusal ("No problem, yes connect").
_NO_PROBLEM_RE = re.compile(r"\bno\s+(?:problem|problems|worries|worry|issue|issues|doubt)\b", re.IGNORECASE)
_UNCERTAIN_RE = re.compile(
    r"(?<![\w])(?:not\s+sure|unsure|confused|maybe|perhaps|don'?t\s+know|pata\s+nahi|"
    r"sochna|soch\s+raha|soch\s+rahi|doubt|not\s+certain)(?![\w])",
    re.IGNORECASE,
)


def _has_unnegated(text: str, pattern: re.Pattern[str]) -> bool:
    """True when at least one match of `pattern` is not cancelled by a nearby negation."""
    for clause in _CLAUSE_SPLIT_RE.split(text):
        for match in pattern.finditer(clause):
            before = clause[max(0, match.start() - 45) : match.start()]
            after = clause[match.end() : match.end() + 15]
            if _NEGATION_RE.search(before) or _NEGATION_AFTER_RE.search(after):
                continue
            return True
    return False


def detect_buyer_decision(text: str) -> str | None:
    """`APPROVED`, `DECLINED`, `CALL_LATER`, or None when the answer is ambiguous.

    Connecting two people is a consent decision, so the bias is towards ``None``:
    "do not connect", "I don't want to join" and "nahi ji" are declines, never approvals,
    and anything uncertain or self-contradictory is asked again rather than assumed.
    """
    if not text:
        return None
    text = _NO_PROBLEM_RE.sub(" ", text)
    if _LATER_RE.search(text):
        # "abhi nahi" / "call me later" contain a negation but never connect anyone.
        return "CALL_LATER"
    if _UNCERTAIN_RE.search(text):
        return None
    approved = _has_unnegated(text, _APPROVE_RE)
    # Every approval word was negated ("do not connect") — that is a decline.
    declined = bool(_DECLINE_RE.search(text)) or (bool(_APPROVE_RE.search(text)) and not approved)
    if declined and not approved:
        return "DECLINED"
    if approved and not declined:
        return "APPROVED"
    return None  # both or neither: ask again, never assume


def detect_refusal(text: str) -> bool:
    """True when the vendor clearly refuses to engage."""
    return bool(text) and bool(_REFUSAL_RE.search(text))


def detect_language(text: str) -> str:
    """`hi-IN`, `hinglish` or `en-IN` from a cheap script/lexicon heuristic."""
    if not text:
        return "en-IN"
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "en-IN"
    devanagari = len(_DEVANAGARI_RE.findall(text))
    if devanagari and devanagari / len(letters) > 0.2:
        return "hi-IN"
    if _HINGLISH_WORDS.search(text):
        return "hinglish"
    return "en-IN"


def not_provided(fields: dict[str, Any]) -> list[str]:
    """Reported fields that are still missing (rendered as "Not Provided" in the UI)."""
    return [name for name in REPORTED_FIELDS if fields.get(name) is None]


def known_total(fields: dict[str, Any]) -> Decimal | None:
    """Total only when every component is known; never assumes a missing component is zero."""
    unit_price = fields.get("unit_price")
    quantity = fields.get("quantity")
    if unit_price is None or quantity is None:
        return None
    subtotal = Decimal(str(unit_price)) * Decimal(str(quantity))
    if fields.get("taxes_included") is True:
        taxable = subtotal
    else:
        freight = fields.get("freight_cost")
        if freight is None:
            return None
        taxable = subtotal + Decimal(str(freight))
    gst = fields.get("gst_percent")
    if fields.get("taxes_included") is True:
        gst_amount = Decimal("0")
    elif gst is None:
        return None
    else:
        gst_amount = taxable * Decimal(str(gst)) / Decimal("100")
    other = fields.get("other_charges")
    total = taxable + gst_amount
    if other is not None:
        total += Decimal(str(other))
    return total.quantize(Decimal("0.01"))


def language_instruction(language: str) -> str:
    """System-prompt line that pins the spoken language."""
    if language == "hi-IN":
        return "Speak in simple Hindi (Devanagari or Roman script as the vendor uses)."
    if language == "hinglish":
        return "Speak in natural Hinglish: Hindi with English business words (price, GST, delivery, warranty)."
    return "Speak in clear Indian English, with simple words."


__all__ = [
    "BOOLEAN_FIELDS",
    "FIELD_LABELS",
    "NUMERIC_FIELDS",
    "QUOTATION_FIELDS",
    "REPORTED_FIELDS",
    "ExtractionResult",
    "detect_buyer_decision",
    "detect_consent",
    "detect_language",
    "detect_refusal",
    "extract_fields",
    "extract_fields_ai",
    "known_total",
    "language_instruction",
    "not_provided",
]
