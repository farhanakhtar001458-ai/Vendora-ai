"""Indian-numbering amount in words (lakh / crore), used on PO PDFs."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

_ONES = (
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)
_TENS = (
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
)


def _two_digits(number: int) -> str:
    if number < 20:
        return _ONES[number]
    tens, ones = divmod(number, 10)
    return _TENS[tens] + (f" {_ONES[ones]}" if ones else "")


def _three_digits(number: int) -> str:
    hundreds, remainder = divmod(number, 100)
    parts: list[str] = []
    if hundreds:
        parts.append(f"{_ONES[hundreds]} Hundred")
    if remainder:
        parts.append(_two_digits(remainder))
    return " ".join(parts)


def integer_to_words(number: int) -> str:
    """Convert a non-negative integer using the Indian numbering system."""
    if number == 0:
        return "Zero"
    if number < 0:
        return f"Minus {integer_to_words(-number)}"

    crore, remainder = divmod(number, 10_000_000)
    lakh, remainder = divmod(remainder, 100_000)
    thousand, remainder = divmod(remainder, 1_000)

    parts: list[str] = []
    if crore:
        parts.append(f"{integer_to_words(crore)} Crore")
    if lakh:
        parts.append(f"{_two_digits(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two_digits(thousand)} Thousand")
    if remainder:
        parts.append(_three_digits(remainder))
    return " ".join(part for part in parts if part)


def inr_words(amount: Decimal | float | int | str, *, include_paise: bool = True) -> str:
    """`145000` -> `One Lakh Forty Five Thousand Rupees Only`."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = value < 0
    value = abs(value)
    rupees = int(value)
    paise = int((value - rupees) * 100)

    words = f"{integer_to_words(rupees)} Rupees"
    if include_paise and paise:
        words += f" and {_two_digits(paise)} Paise"
    words += " Only"
    return f"Minus {words}" if negative else words


def inr_grouped(amount: Decimal | float | int | str) -> str:
    """Indian digit grouping with paise: `1450000.5` -> `14,50,000.50`."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = value < 0
    value = abs(value)
    whole = int(value)
    paise = int((value - whole) * 100)
    digits = str(whole)
    if len(digits) <= 3:
        grouped = digits
    else:
        head, tail = digits[:-3], digits[-3:]
        chunks: list[str] = []
        while len(head) > 2:
            chunks.insert(0, head[-2:])
            head = head[:-2]
        if head:
            chunks.insert(0, head)
        grouped = ",".join(chunks + [tail])
    return f"{'-' if negative else ''}{grouped}.{paise:02d}"


__all__ = ["integer_to_words", "inr_grouped", "inr_words"]
