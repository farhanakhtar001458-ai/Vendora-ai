"""Small shared helpers used across services."""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP

UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def utcnow() -> datetime:
    return datetime.now(UTC)


def money(value: Decimal | float | int | str) -> Decimal:
    """Quantise a value to 2 decimal places using half-up rounding."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def sanitize_filename(name: str, *, fallback: str = "upload") -> str:
    """Sanitise a user-supplied filename (no paths, no control chars)."""
    base = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    base = base.replace("\\", "/").split("/")[-1].strip().strip(".")
    base = UNSAFE_FILENAME_RE.sub("_", base)
    base = re.sub(r"_{2,}", "_", base)
    if not base or base in {".", ".."}:
        base = fallback
    return base[:120]


def storage_key(*parts: str) -> str:
    """Build a tenant-namespaced object key."""
    cleaned = [p.strip("/") for p in parts if p and p.strip("/")]
    return "/".join(cleaned)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


def percent(part: Decimal, whole: Decimal) -> Decimal:
    if whole == 0:
        return Decimal("0.00")
    return money((part / whole) * 100)
