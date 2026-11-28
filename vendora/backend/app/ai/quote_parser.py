"""Quote parsing: text, PDF, spreadsheet and image documents → structured JSON.

Determinism matters here: in `MOCK_AI` mode extraction is regex-driven so results
are reproducible, and the LLM is only consulted for genuinely ambiguous input.
`confidence_score` is computed from objective signals (see docstring below) —
never randomly.

Confidence formula
------------------
    base        = source weight (xlsx/csv 0.90, pdf 0.82, image 0.70, text 0.75)
    presence    = fraction of {unit_price, gst, freight, credit, delivery} found
    agreement   = +0.08 when the regex price equals the model price (±1%)
    penalties   = -0.12 per danger anomaly, -0.05 per warning anomaly
    confidence  = clamp(base*presence + agreement + penalties, 0.0, 1.0)
"""

from __future__ import annotations

import csv
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.ai import mock_payloads
from app.ai.llm_client import LLMError, complete_json, is_mock_mode
from app.ai.prompts import QUOTE_SCHEMA, QUOTE_SYSTEM_PROMPT, quote_user_prompt
from app.services.costing import (
    FREIGHT_ANOMALY_RATIO,
    OVER_BUDGET_TOLERANCE,
    STANDARD_GST_PERCENT,
)

logger = logging.getLogger("vendora.ai.parser")

GST_RATES = {0, 5, 12, 18, 28}
_AMOUNT = r"(\d[\d,]*(?:\.\d+)?)"
_CURRENCY = r"(?:rs\.?|inr|₹|rupees)?\s*"

_PRICE_PATTERNS = [
    re.compile(
        rf"{_CURRENCY}{_AMOUNT}\s*(?:/|per)\s*(?:kg|nos|pcs|pc|unit|carton|box|mt|litre|ltr|mtr|set|roll|bag)\b",
        re.IGNORECASE,
    ),
    re.compile(rf"(?:unit\s*price|rate|price|basic)\s*[:\-]?\s*{_CURRENCY}{_AMOUNT}", re.IGNORECASE),
]
# A number immediately followed by these words is a timeline, not a price.
_TIMELINE_AHEAD = re.compile(r"^\s*(?:days?|din|hours?|ghant|percent|%)", re.IGNORECASE)
_GST_PATTERNS = [
    re.compile(r"gst\s*(?:@|:)?\s*(\d{1,2}(?:\.\d+)?)\s*%", re.IGNORECASE),
    re.compile(r"(\d{1,2}(?:\.\d+)?)\s*%\s*(?:gst|tax)", re.IGNORECASE),
    re.compile(r"tax\s*[:\-]?\s*(\d{1,2}(?:\.\d+)?)\s*%", re.IGNORECASE),
]
_FREIGHT_PATTERNS = [
    re.compile(rf"freight\s*(?:cost)?\s*[:\-]?\s*{_CURRENCY}{_AMOUNT}", re.IGNORECASE),
    re.compile(rf"transport(?:ation)?\s*(?:cost)?\s*[:\-]?\s*{_CURRENCY}{_AMOUNT}", re.IGNORECASE),
    re.compile(rf"delivery\s*charges?\s*[:\-]?\s*{_CURRENCY}{_AMOUNT}", re.IGNORECASE),
]
_CREDIT_PATTERNS = [
    re.compile(r"(?:credit|payment\s*terms?)\s*[:\-]?\s*(\d{1,3})\s*(?:days?|din)", re.IGNORECASE),
    re.compile(r"(\d{1,3})\s*(?:days?|din)\s*(?:ka\s*)?(?:credit|payment)", re.IGNORECASE),
    re.compile(r"(?:payment|credit)[^\n]{0,24}?(\d{1,3})\s*(?:days?|din)", re.IGNORECASE),
    re.compile(r"(\d{1,3})\s*(?:days?|din)\s+(?:ka|ki|ke)\b", re.IGNORECASE),
]
_DELIVERY_PATTERNS = [
    re.compile(
        r"delivery\s*(?:in|within)?\s*[:\-]?\s*(\d{1,3})\s*(?:days?|din|working\s*days?)", re.IGNORECASE
    ),
    re.compile(r"(\d{1,3})\s*(?:days?|din)\s*(?:me|mein)\b", re.IGNORECASE),
    re.compile(r"(\d{1,3})\s*(?:days?|din)\s*(?:delivery|dispatch)", re.IGNORECASE),
]
_VALIDITY_PATTERNS = [
    re.compile(r"valid(?:ity)?\s*(?:for|upto|until)?\s*[:\-]?\s*(\d{1,3})\s*(?:days?|din)", re.IGNORECASE),
    re.compile(
        r"valid\s*(?:till|until)\s*[:\-]?\s*(\d{1,2}[\/\-][A-Za-z]{3}[\/\-]\d{2,4}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",
        re.IGNORECASE,
    ),
]
_QTY_PATTERNS = [
    re.compile(r"(?:quantity|qty)\s*[:\-]?\s*(\d[\d,]*(?:\.\d+)?)\s*([A-Za-z]{1,6})?", re.IGNORECASE),
    re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(kg|nos|pcs|mt|cartons?|boxes|litres?|ltr)\b", re.IGNORECASE),
]
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


class UnsupportedDocumentError(ValueError):
    """Raised when a document type cannot be read in the current mode."""


@dataclass(slots=True)
class ParsedQuote:
    unit_price: Decimal | None = None
    gst_percent: Decimal | None = None
    freight_cost: Decimal | None = None
    credit_days: int | None = None
    delivery_days: int | None = None
    validity_date: date | None = None
    item_name: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    confidence_score: Decimal = Decimal("0.000")
    anomalies: list[dict[str, Any]] = field(default_factory=list)
    raw_text: str = ""
    model: str = "regex"
    used_mock: bool = True


# --------------------------------------------------------------------------- #
# Extraction helpers
# --------------------------------------------------------------------------- #


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    cleaned = re.sub(r"[^0-9.\-]", "", str(value))
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _first_amount(
    patterns: list[re.Pattern[str]], text: str, *, max_value: float | None = None
) -> Decimal | None:
    for pattern in patterns:
        for match in pattern.finditer(text):
            value = _to_decimal(match.group(1))
            if value is None or value <= 0:
                continue
            if max_value is not None and float(value) > max_value:
                continue
            if pattern.groups >= 1 and _TIMELINE_AHEAD.match(
                text[match.end(1) if match.lastindex else match.end() :]
            ):
                continue
            return value
    return None


def _first_int(patterns: list[re.Pattern[str]], text: str, *, upper: int = 365) -> int | None:
    for pattern in patterns:
        for match in pattern.finditer(text):
            try:
                value = int(float(match.group(1)))
            except (TypeError, ValueError):
                continue
            if 0 <= value <= upper:
                return value
    return None


def _parse_date(value: Any, *, fallback_days: int | None = None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None
    slash = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})$", text)
    if slash:
        day, month, year = int(slash.group(1)), int(slash.group(2)), int(slash.group(3))
        if year < 100:
            year += 2000
        try:
            return date(year, month, day)
        except ValueError:
            return None
    worded = re.match(r"^(\d{1,2})[-/\s]([A-Za-z]{3,9})[-/\s](\d{2,4})$", text)
    if worded:
        month = _MONTHS.get(worded.group(2)[:3].lower())
        year = int(worded.group(3))
        if year < 100:
            year += 2000
        if month:
            try:
                return date(year, month, int(worded.group(1)))
            except ValueError:
                return None
    if fallback_days is not None:
        return date.today() + timedelta(days=fallback_days)
    return None


def _regex_extract(text: str) -> dict[str, Any]:
    """Local, deterministic extraction used before (or instead of) the model."""
    gst: Decimal | None = None
    for pattern in _GST_PATTERNS:
        for match in pattern.finditer(text):
            candidate = _to_decimal(match.group(1))
            if candidate is not None and int(candidate) in GST_RATES:
                gst = candidate
                break
        if gst is not None:
            break

    price = None
    for pattern in _PRICE_PATTERNS:
        price = _first_amount([pattern], text)
        if price is not None and price > 0:
            break

    freight = _first_amount(_FREIGHT_PATTERNS, text)
    credit = _first_int(_CREDIT_PATTERNS, text, upper=365)
    delivery = _first_int(_DELIVERY_PATTERNS, text, upper=180)

    validity: date | None = None
    for pattern in _VALIDITY_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        raw = match.group(1)
        if raw.isdigit():
            validity = date.today() + timedelta(days=int(raw))
        else:
            validity = _parse_date(raw)
        if validity:
            break

    quantity = None
    unit = None
    for pattern in _QTY_PATTERNS:
        match = pattern.search(text)
        if match:
            quantity = _to_decimal(match.group(1))
            if match.lastindex and match.lastindex >= 2 and match.group(2):
                unit = match.group(2).upper()
            if quantity:
                break

    extracted: dict[str, Any] = {
        "unit_price": price,
        "gst_percent": gst,
        "freight_cost": freight,
        "credit_days": credit,
        "delivery_days": delivery,
        "validity_date": validity,
        "quantity": quantity,
        "unit": unit,
    }
    # Column-major PDF text (header run + values block) and label/value pairs
    # fill whatever prose patterns missed.
    for key, value in _columnar_extract(text).items():
        if extracted.get(key) in (None, 0):
            extracted[key] = value
    for key, pattern in _LINE_FIELD_HINTS.items():
        if extracted.get(key) not in (None, 0):
            continue
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for index, line in enumerate(lines[:-1]):
            if pattern.match(line):
                candidate = _number_from(lines[index + 1])
                if candidate is None:
                    continue
                if key == "gst_percent" and int(candidate) not in GST_RATES:
                    continue
                if key in {"credit_days", "delivery_days"}:
                    extracted[key] = int(candidate)
                else:
                    extracted[key] = candidate
                break
    return extracted


def _spreadsheet_text(content: bytes, filename: str) -> str:
    """Render a spreadsheet quote as tab-separated text for extraction."""
    lowered = filename.lower()
    if lowered.endswith(".csv"):
        decoded = content.decode("utf-8-sig", errors="replace")
        rows = list(csv.reader(io.StringIO(decoded)))
        return "\n".join("\t".join(cell.strip() for cell in row) for row in rows[:200])

    try:
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # pragma: no cover - corrupted workbooks
        raise UnsupportedDocumentError(f"Could not read spreadsheet: {exc}") from exc

    lines: list[str] = []
    for sheet in workbook.worksheets[:3]:
        for row in sheet.iter_rows(values_only=True, max_row=200):
            cells = [str(cell).strip() for cell in row if cell not in (None, "")]
            if cells:
                lines.append("\t".join(cells))
    workbook.close()
    return "\n".join(lines)


def _pdf_text(content: bytes) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        pages = [(page.extract_text() or "") for page in reader.pages[:6]]
        text = "\n".join(pages).strip()
    except Exception as exc:
        raise UnsupportedDocumentError(f"Could not read PDF: {exc}") from exc
    if not text:
        raise UnsupportedDocumentError("The PDF has no extractable text (scanned image?)")
    return text


_HEADER_TOKENS = {
    "item": "item",
    "description": "item",
    "product": "item",
    "qty": "quantity",
    "quantity": "quantity",
    "unit": "unit",
    "uom": "unit",
    "rate": "unit_price",
    "price": "unit_price",
    "unit price": "unit_price",
    "basic": "unit_price",
    "gst": "gst_percent",
    "gst %": "gst_percent",
    "tax": "gst_percent",
    "tax %": "gst_percent",
    "freight": "freight_cost",
    "transport": "freight_cost",
    "transportation": "freight_cost",
    "credit": "credit_days",
    "credit days": "credit_days",
    "payment": "credit_days",
    "delivery": "delivery_days",
    "lead time": "delivery_days",
    "delivery days": "delivery_days",
}

_LINE_FIELD_HINTS = {
    "unit_price": re.compile(r"^(?:unit\s*price|rate|price|basic\s*rate)$", re.IGNORECASE),
    "gst_percent": re.compile(r"^(?:gst(?:\s*%\s*)?|tax(?:\s*%\s*)?)$", re.IGNORECASE),
    "freight_cost": re.compile(r"^(?:freight|transport(?:ation)?|delivery\s*charges?)$", re.IGNORECASE),
    "credit_days": re.compile(r"^(?:credit|payment\s*terms?|credit\s*days?)$", re.IGNORECASE),
    "delivery_days": re.compile(r"^(?:delivery|lead\s*time|delivery\s*days?)$", re.IGNORECASE),
    "quantity": re.compile(r"^(?:qty|quantity)$", re.IGNORECASE),
}


def _number_from(cell: str) -> Decimal | None:
    match = re.search(r"(-?\d[\d,]*(?:\.\d+)?)", cell or "")
    return _to_decimal(match.group(1)) if match else None


def _columnar_extract(text: str) -> dict[str, Any]:
    """Extract from PDF-like column-major text: a header run followed by values.

    PDF text extraction commonly emits one table cell per line, e.g.
    ``Item / Qty / Rate / GST / Freight / Credit / Delivery`` followed by the
    values in the same order. This reads that layout positionally.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 6:
        return {}

    best: dict[str, Any] = {}
    for start in range(len(lines)):
        headers: list[str] = []
        index = start
        while index < len(lines) and lines[index].lower().rstrip(":") in _HEADER_TOKENS:
            headers.append(_HEADER_TOKENS[lines[index].lower().rstrip(":")])
            index += 1
        if len(headers) < 3:
            continue

        values = lines[index:]
        if len(values) < len(headers):
            continue
        collected: dict[str, Any] = {}
        for chunk_start in range(0, len(values) - len(headers) + 1, len(headers)):
            chunk = values[chunk_start : chunk_start + len(headers)]
            if not any(re.search(r"\d", cell) for cell in chunk):
                break
            for header, cell in zip(headers, chunk, strict=False):
                if header in {"item", "unit", "quantity"}:
                    continue
                if header in collected:
                    continue
                if header == "gst_percent":
                    candidate = _number_from(cell)
                    if candidate is not None and int(candidate) in GST_RATES:
                        collected[header] = candidate
                elif header in {"credit_days", "delivery_days"}:
                    candidate = _number_from(cell)
                    if candidate is not None and 0 <= int(candidate) <= 365:
                        collected[header] = int(candidate)
                else:
                    candidate = _number_from(cell)
                    if candidate is not None and candidate > 0:
                        collected[header] = candidate
            if len(collected) >= len([h for h in headers if h not in {"item", "unit", "quantity"}]):
                break
        if len(collected) > len(best):
            best = collected
    return best


def _looks_like_table(text: str) -> bool:
    """A spreadsheet-style block lets us read columns instead of prose."""
    lowered = text.lower()
    header_hits = sum(1 for token in ("rate", "price", "gst", "freight", "credit") if token in lowered)
    return header_hits >= 3 and ("\t" in text or "|" in text)


def _table_extract(text: str) -> dict[str, Any]:
    """Best-effort columnar extraction for tab/pipe separated quote tables."""
    rows = [re.split(r"[\t|]", row) for row in text.splitlines() if row.strip()]
    if not rows:
        return {}
    header = [cell.strip().lower() for cell in rows[0]]
    if not any("rate" in cell or "price" in cell for cell in header):
        # headers may be on the first row containing >= 3 keywords
        for index, row in enumerate(rows[:5]):
            lowered = [cell.strip().lower() for cell in row]
            if any("rate" in cell or "price" in cell for cell in lowered):
                header = lowered
                rows = rows[index + 1 :]
                break

    def column(*keywords: str) -> int | None:
        for position, cell in enumerate(header):
            if any(keyword in cell for keyword in keywords):
                return position
        return None

    data_row = next((row for row in rows if len(row) >= 3 and any(re.search(r"\d", c) for c in row)), None)
    if data_row is None:
        return {}

    def value_at(index: int | None) -> str | None:
        if index is None or index >= len(data_row):
            return None
        return data_row[index]

    result: dict[str, Any] = {}
    price_col = column("rate", "price")
    if price_col is not None:
        result["unit_price"] = _to_decimal(value_at(price_col))
    gst_col = column("gst", "tax")
    if gst_col is not None:
        candidate = _to_decimal(value_at(gst_col))
        if candidate is not None and int(candidate) in GST_RATES:
            result["gst_percent"] = candidate
    freight_col = column("freight", "transport")
    if freight_col is not None:
        result["freight_cost"] = _to_decimal(value_at(freight_col))
    credit_col = column("credit", "payment")
    if credit_col is not None:
        result["credit_days"] = _first_int(
            [re.compile(r"(\d{1,3})")], str(value_at(credit_col) or ""), upper=365
        )
    delivery_col = column("delivery", "lead")
    if delivery_col is not None:
        result["delivery_days"] = _first_int(
            [re.compile(r"(\d{1,3})")], str(value_at(delivery_col) or ""), upper=180
        )
    return {key: value for key, value in result.items() if value is not None}


def extract_text(
    *, raw_text: str | None, file_bytes: bytes | None, filename: str | None, content_type: str | None
) -> tuple[str, str]:
    """Return `(text, source_kind)` for any supported document."""
    if raw_text and raw_text.strip():
        return raw_text.strip(), "text"

    if file_bytes is None:
        return "", "text"

    name = (filename or "").lower()
    mime = (content_type or "").lower()

    if name.endswith((".xlsx", ".xlsm", ".csv")) or "spreadsheet" in mime:
        return _spreadsheet_text(file_bytes, name or "quote.csv"), "spreadsheet"
    if name.endswith(".pdf") or "pdf" in mime:
        return _pdf_text(file_bytes), "pdf"
    if name.endswith((".png", ".jpg", ".jpeg")) or mime.startswith("image/"):
        if is_mock_mode():
            raise UnsupportedDocumentError(
                "Image quotes need a vision model. Set MOCK_AI=false with an API key, "
                "or upload a PDF/XLSX/CSV, or paste the vendor text."
            )
        return "", "image"
    raise UnsupportedDocumentError(f"Unsupported document type: {filename or mime or 'unknown'}")


# --------------------------------------------------------------------------- #
# Anomaly detection
# --------------------------------------------------------------------------- #


def evaluate_anomalies(
    *,
    parsed: dict[str, Any],
    rfq: Any,
    gst_expected: Decimal = STANDARD_GST_PERCENT,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Flag commercially risky terms. Pure function over parsed values + RFQ."""
    anomalies: list[dict[str, Any]] = []
    unit_price = _to_decimal(parsed.get("unit_price"))
    gst = _to_decimal(parsed.get("gst_percent"))
    freight = _to_decimal(parsed.get("freight_cost")) or Decimal("0")
    delivery_days = parsed.get("delivery_days")
    quantity = _to_decimal(parsed.get("quantity")) or _to_decimal(getattr(rfq, "quantity", None))

    if unit_price is None or unit_price <= 0:
        anomalies.append(
            {
                "code": "MISSING_FIELD",
                "severity": "danger",
                "message": "Unit price could not be read from this quote",
            }
        )
        return anomalies

    subtotal = unit_price * (quantity or Decimal("1"))

    if gst is None or gst <= 0:
        anomalies.append(
            {
                "code": "MISSING_GST",
                "severity": "danger",
                "message": "No GST is mentioned — confirm whether the vendor is GST registered",
            }
        )
    elif int(gst) not in GST_RATES:
        anomalies.append(
            {
                "code": "MISSING_GST",
                "severity": "warning",
                "message": f"GST of {gst}% is not a standard slab (0/5/12/18/28)",
            }
        )
    elif gst != gst_expected and str(getattr(rfq, "item_name", "")).strip():
        anomalies.append(
            {
                "code": "MISSING_GST",
                "severity": "danger",
                "message": (f"Vendor quoted {gst}% GST but {int(gst_expected)}% applies to this item class"),
            }
        )

    if subtotal > 0 and (freight / subtotal) > FREIGHT_ANOMALY_RATIO:
        ratio = (freight / subtotal * 100).quantize(Decimal("0.1"))
        anomalies.append(
            {
                "code": "HIGH_FREIGHT",
                "severity": "danger",
                "message": f"Freight is {ratio}% of the goods value (benchmark 15%)",
            }
        )

    deadline = getattr(rfq, "deadline", None)
    if deadline is not None and delivery_days is not None:
        remaining = (deadline - (today or date.today())).days
        try:
            delivery_int = int(delivery_days)
        except (TypeError, ValueError):
            delivery_int = None
        if delivery_int is not None:
            if delivery_int > remaining:
                anomalies.append(
                    {
                        "code": "DELIVERY_PAST_DEADLINE",
                        "severity": "danger",
                        "message": (
                            f"Delivery in {delivery_int} days misses the deadline ({remaining} days left)"
                        ),
                    }
                )
            elif remaining - delivery_int <= 3:
                anomalies.append(
                    {
                        "code": "LEAD_TIME_TIGHT",
                        "severity": "warning",
                        "message": (
                            f"Delivery leaves only {max(remaining - delivery_int, 0)} day(s) "
                            f"of buffer before the deadline"
                        ),
                    }
                )

    target_budget = _to_decimal(getattr(rfq, "target_budget", None))
    if (
        target_budget
        and target_budget > 0
        and subtotal > target_budget * (Decimal("1") + OVER_BUDGET_TOLERANCE)
    ):
        over = ((subtotal / target_budget - 1) * 100).quantize(Decimal("0.1"))
        anomalies.append(
            {
                "code": "OVER_TARGET_BUDGET",
                "severity": "warning",
                "message": f"Goods value is {over}% above the RFQ target budget",
            }
        )

    requested_unit = str(getattr(rfq, "unit", "") or "").upper()
    quoted_unit = str(parsed.get("unit") or "").upper()
    if requested_unit and quoted_unit:
        aliases = {
            "NOS": {"NOS", "PCS", "PC", "UNITS", "UNIT"},
            "PCS": {"NOS", "PCS", "PC", "UNITS", "UNIT"},
            "KG": {"KG", "KGS", "KILOGRAM", "KGS."},
            "MT": {"MT", "TON", "TONNE", "MTS"},
        }
        allowed = aliases.get(requested_unit, {requested_unit})
        if quoted_unit not in allowed and requested_unit not in quoted_unit:
            anomalies.append(
                {
                    "code": "UNIT_MISMATCH",
                    "severity": "warning",
                    "message": f"Vendor quoted in {quoted_unit} but the RFQ asks for {requested_unit}",
                }
            )

    return anomalies


def _confidence(
    *,
    source_kind: str,
    fields: dict[str, Any],
    regex: dict[str, Any],
    llm_price: Decimal | None,
    anomalies: list[dict[str, Any]],
) -> Decimal:
    base = {"spreadsheet": 0.90, "pdf": 0.82, "image": 0.70}.get(source_kind, 0.75)
    required = ["unit_price", "gst_percent", "freight_cost", "credit_days", "delivery_days"]
    present = sum(1 for key in required if fields.get(key) is not None)
    presence = present / len(required)

    agreement = Decimal("0")
    regex_price = regex.get("unit_price")
    if llm_price and regex_price and regex_price > 0:
        delta = abs(llm_price - regex_price) / regex_price
        if delta <= Decimal("0.01"):
            agreement = Decimal("0.08")

    penalties = Decimal("0")
    for anomaly in anomalies:
        if anomaly.get("severity") == "danger":
            penalties -= Decimal("0.12")
        elif anomaly.get("severity") == "warning":
            penalties -= Decimal("0.05")

    score = Decimal(str(base)) * Decimal(str(presence)) + agreement + penalties
    return max(Decimal("0.000"), min(score, Decimal("1.000"))).quantize(Decimal("0.001"))


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #


async def parse_quote(
    *,
    raw_text: str | None = None,
    file_bytes: bytes | None = None,
    filename: str | None = None,
    content_type: str | None = None,
    rfq: Any,
    vendor: Any,
) -> ParsedQuote:
    """Extract structured commercial terms from any supported vendor document.

    Never raises on messy content: unreadable input yields `None` fields, a
    `MISSING_FIELD` anomaly and a low confidence score.
    """
    try:
        text, source_kind = extract_text(
            raw_text=raw_text, file_bytes=file_bytes, filename=filename, content_type=content_type
        )
    except UnsupportedDocumentError as exc:
        return ParsedQuote(
            confidence_score=Decimal("0.000"),
            anomalies=[
                {
                    "code": "MISSING_FIELD",
                    "severity": "danger",
                    "message": str(exc),
                }
            ],
            raw_text="",
            model="unsupported",
        )

    if not text.strip():
        return ParsedQuote(
            confidence_score=Decimal("0.000"),
            anomalies=[
                {
                    "code": "MISSING_FIELD",
                    "severity": "danger",
                    "message": "No readable text was found in this document",
                }
            ],
            raw_text="",
        )

    regex = _regex_extract(text)
    if _looks_like_table(text):
        regex.update({k: v for k, v in _table_extract(text).items() if v is not None})

    item_name = str(getattr(rfq, "item_name", "") or "")
    vendor_name = str(getattr(vendor, "company_name", "") or "Vendor")

    model_fields: dict[str, Any] = {}
    model_label = "regex"
    used_mock = is_mock_mode()

    if not used_mock:
        try:
            mock = mock_payloads.mock_parsed_json(item_name, vendor_name, 0)
            result = await complete_json(
                system_prompt=QUOTE_SYSTEM_PROMPT,
                user_prompt=quote_user_prompt(
                    item_name=item_name,
                    quantity=getattr(rfq, "quantity", None),
                    unit=getattr(rfq, "unit", None),
                    deadline=str(getattr(rfq, "deadline", "") or ""),
                    target_budget=getattr(rfq, "target_budget", None),
                    vendor_name=vendor_name,
                    source_kind=source_kind,
                    content=text,
                ),
                images=[(file_bytes, content_type or "image/png")]
                if source_kind == "image" and file_bytes
                else None,
                schema_hint=QUOTE_SCHEMA,
                mock_payload=mock,
            )
            model_fields = result.payload or {}
            model_label = result.model
        except LLMError as exc:
            logger.warning("quote_llm_failed: %s", exc)

    # The model wins where it is confident; regex fills the gaps.
    merged: dict[str, Any] = {}
    for key in (
        "unit_price",
        "gst_percent",
        "freight_cost",
        "credit_days",
        "delivery_days",
        "validity_date",
        "item_name",
        "quantity",
        "unit",
    ):
        model_value = model_fields.get(key)
        regex_value = regex.get(key)
        value = model_value if model_value not in (None, "", 0) else regex_value
        merged[key] = value

    unit_price = _to_decimal(merged.get("unit_price"))
    gst = _to_decimal(merged.get("gst_percent"))
    if gst is not None and int(gst) not in GST_RATES and gst not in {Decimal("1.5"), Decimal("2.5")}:
        annualised = gst
        if annualised in {Decimal("0.18"), Decimal("0.12"), Decimal("0.05")}:
            gst = annualised * 100
        elif annualised in {Decimal("1.8"), Decimal("2.8")}:
            gst = annualised * 10

    freight = _to_decimal(merged.get("freight_cost"))
    if freight is not None and freight < 0:
        freight = Decimal("0")

    credit = merged.get("credit_days")
    delivery = merged.get("delivery_days")
    try:
        credit_int = int(float(credit)) if credit is not None else None
    except (TypeError, ValueError):
        credit_int = None
    try:
        delivery_int = int(float(delivery)) if delivery is not None else None
    except (TypeError, ValueError):
        delivery_int = None

    validity = _parse_date(merged.get("validity_date"))
    if validity is None and isinstance(regex.get("validity_date"), date):
        validity = regex["validity_date"]

    quantity = _to_decimal(merged.get("quantity"))
    if quantity is None or quantity <= 0:
        quantity = _to_decimal(getattr(rfq, "quantity", None))
    unit = (str(merged.get("unit")) if merged.get("unit") else None) or getattr(rfq, "unit", None)

    fields = {
        "unit_price": unit_price,
        "gst_percent": gst,
        "freight_cost": freight,
        "credit_days": credit_int,
        "delivery_days": delivery_int,
        "item_name": merged.get("item_name") or item_name or None,
        "quantity": quantity,
        "unit": unit,
    }
    anomalies = evaluate_anomalies(parsed=fields, rfq=rfq)

    confidence = _confidence(
        source_kind=source_kind,
        fields=fields,
        regex=regex,
        llm_price=unit_price if model_fields else None,
        anomalies=anomalies,
    )
    if confidence < Decimal("0.600") and not any(a["code"] == "LOW_CONFIDENCE" for a in anomalies):
        anomalies.append(
            {
                "code": "LOW_CONFIDENCE",
                "severity": "warning",
                "message": "Parsing confidence is low — verify the extracted values before approving",
            }
        )

    return ParsedQuote(
        unit_price=unit_price,
        gst_percent=gst,
        freight_cost=freight,
        credit_days=credit_int,
        delivery_days=delivery_int,
        validity_date=validity,
        item_name=fields["item_name"],
        quantity=quantity,
        unit=str(unit) if unit else None,
        confidence_score=confidence,
        anomalies=anomalies,
        raw_text=text[:20000],
        model=model_label,
        used_mock=used_mock,
    )


def parse_quote_sync(**kwargs: Any) -> ParsedQuote:
    """Synchronous convenience wrapper (used by scripts and tests)."""
    import asyncio

    return asyncio.run(parse_quote(**kwargs))


__all__ = [
    "ParsedQuote",
    "UnsupportedDocumentError",
    "evaluate_anomalies",
    "extract_text",
    "parse_quote",
    "parse_quote_sync",
]
