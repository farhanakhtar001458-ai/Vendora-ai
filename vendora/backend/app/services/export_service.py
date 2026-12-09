"""CSV / XLSX exports for the comparison matrix and the purchase-order register.

Everything is generated in memory and streamed to the client with a
deterministic filename so exports are reproducible and testable.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.schemas.rfq import ComparisonOut
from app.utils import utcnow

ExportFormat = Literal["csv", "xlsx"]

CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_COMPARISON_HEADERS = [
    "Rank",
    "Vendor",
    "Vendor rating",
    "Quantity",
    "Unit price",
    "Goods value",
    "Freight",
    "GST %",
    "GST amount",
    "Total landed cost",
    "Credit days",
    "Delivery days",
    "Validity",
    "AI score",
    "Confidence",
    "Lowest landed cost",
    "Best AI score",
    "Savings vs highest",
    "Anomalies",
]

_PO_HEADERS = [
    "PO number",
    "RFQ",
    "Vendor",
    "Total amount",
    "Status",
    "Approved by",
    "Approved at",
    "Created at",
    "PDF archived",
]


def _anomaly_text(anomalies: list[Any]) -> str:
    labels: list[str] = []
    for anomaly in anomalies or []:
        if isinstance(anomaly, dict):
            code = str(anomaly.get("code") or "").replace("_", " ").title()
            if code:
                labels.append(code)
        else:  # pragma: no cover - defensive
            labels.append(str(anomaly))
    return "; ".join(labels)


def _comparison_rows(comparison: ComparisonOut) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for row in comparison.rows:
        goods_value = round(row.unit_price * row.quantity, 2)
        rows.append(
            [
                row.rank,
                row.vendor_name,
                round(row.vendor_rating, 1),
                row.quantity,
                round(row.unit_price, 2),
                goods_value,
                round(row.freight_cost, 2),
                round(row.gst_percent, 2),
                round(row.gst_amount, 2),
                round(row.total_landed_cost, 2),
                row.credit_days,
                row.delivery_days,
                row.validity_date.isoformat() if row.validity_date else "",
                round(row.ai_score, 2),
                round(row.confidence_score, 3),
                "Yes" if row.is_lowest_landed_cost else "",
                "Yes" if row.is_best_score else "",
                round(row.savings_vs_highest, 2),
                _anomaly_text(row.anomalies),
            ]
        )
    return rows


def _csv_bytes(
    header: list[str], rows: list[list[Any]], *, title_rows: list[list[Any]] | None = None
) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    for row in title_rows or []:
        writer.writerow(row)
    if title_rows:
        writer.writerow([])
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8-sig")


def _xlsx_bytes(
    header: list[str],
    rows: list[list[Any]],
    *,
    sheet_title: str,
    title_rows: list[list[Any]] | None = None,
    money_columns: set[int] | None = None,
) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_title

    thin = Side(style="thin", color="E2E8F0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="F8FAFC")
    header_font = Font(bold=True, size=11, color="475569")
    title_font = Font(bold=True, size=14, color="0F172A")

    current_row = 1
    for title in title_rows or []:
        sheet.cell(row=current_row, column=1, value=title[0] if title else "").font = title_font
        for offset, value in enumerate(title[1:], start=2):
            cell = sheet.cell(row=current_row, column=offset, value=value)
            cell.font = Font(size=11, color="475569")
        current_row += 1
    if title_rows:
        current_row += 1

    for column_index, label in enumerate(header, start=1):
        cell = sheet.cell(row=current_row, column=column_index, value=label)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = border
    header_row = current_row
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)

    money_columns = money_columns or set()
    for row_offset, row in enumerate(rows, start=1):
        for column_index, value in enumerate(row, start=1):
            cell = sheet.cell(row=header_row + row_offset, column=column_index, value=value)
            cell.border = border
            if column_index - 1 in money_columns and isinstance(value, int | float):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right")
            elif isinstance(value, int | float):
                cell.alignment = Alignment(horizontal="right")
            if isinstance(value, date | datetime):  # pragma: no cover - defensively formatted
                cell.number_format = "yyyy-mm-dd"

    for column_index, label in enumerate(header, start=1):
        width = max(len(str(label)) + 4, 12)
        sheet.column_dimensions[get_column_letter(column_index)].width = min(width, 42)

    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def export_rfq_comparison(comparison: ComparisonOut, *, fmt: ExportFormat = "csv") -> tuple[bytes, str, str]:
    """Return `(payload, filename, media_type)` for one RFQ's comparison matrix."""
    rfq = comparison.rfq
    rows = _comparison_rows(comparison)
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    base = f"vendora-{rfq.rfq_code.lower()}-comparison"

    title_rows = [
        ["Vendora — RFQ comparison"],
        ["RFQ", rfq.rfq_code],
        ["Title", rfq.title],
        ["Item", f"{rfq.item_name} · {rfq.quantity:,.2f} {rfq.unit}"],
        ["Deadline", rfq.deadline.strftime("%d %b %Y")],
        [
            "Target budget",
            f"{comparison.target_budget:,.2f}" if comparison.target_budget is not None else "Not set",
        ],
        [
            "Lowest landed cost",
            f"{comparison.lowest_landed_cost:,.2f}" if comparison.lowest_landed_cost is not None else "—",
        ],
        ["Potential savings", f"{comparison.potential_savings:,.2f} ({comparison.savings_percent:.1f}%)"],
        ["Weights", "Cost 50% · Delivery 25% · Rating 15% · Credit 10%"],
    ]

    if fmt == "xlsx":
        payload = _xlsx_bytes(
            _COMPARISON_HEADERS,
            rows,
            sheet_title="Comparison",
            title_rows=title_rows,
            money_columns={4, 5, 6, 8, 9, 17},
        )
        return payload, f"{base}-{stamp}.xlsx", XLSX_MEDIA_TYPE

    payload = _csv_bytes(_COMPARISON_HEADERS, rows, title_rows=title_rows)
    return payload, f"{base}-{stamp}.csv", CSV_MEDIA_TYPE


def export_purchase_orders(
    orders: list[dict[str, Any]], *, fmt: ExportFormat = "csv", currency: str = "INR"
) -> tuple[bytes, str, str]:
    """Purchase-order register export (list of `PurchaseOrderOut` dicts)."""
    rows: list[list[Any]] = []
    for order in orders:
        approved_at = order.get("approved_at")
        created_at = order.get("created_at")
        rows.append(
            [
                order.get("po_number"),
                order.get("rfq_code"),
                order.get("vendor_name"),
                round(float(order.get("total_amount") or 0), 2),
                str(order.get("status")),
                order.get("approved_by_name") or "",
                approved_at.strftime("%Y-%m-%d %H:%M") if isinstance(approved_at, datetime) else "",
                created_at.strftime("%Y-%m-%d %H:%M") if isinstance(created_at, datetime) else "",
                "Yes" if order.get("has_pdf") else "No",
            ]
        )

    stamp = utcnow().strftime("%Y%m%d-%H%M")
    title_rows = [
        ["Vendora — Purchase order register"],
        ["Currency", currency],
        ["Orders", len(rows)],
        [
            "Total value",
            f"{sum(float(o.get('total_amount') or 0) for o in orders):,.2f}",
        ],
    ]

    if fmt == "xlsx":
        payload = _xlsx_bytes(
            _PO_HEADERS,
            rows,
            sheet_title="Purchase orders",
            title_rows=title_rows,
            money_columns={3},
        )
        return payload, f"vendora-purchase-orders-{stamp}.xlsx", XLSX_MEDIA_TYPE

    payload = _csv_bytes(_PO_HEADERS, rows, title_rows=title_rows)
    return payload, f"vendora-purchase-orders-{stamp}.csv", CSV_MEDIA_TYPE


def export_rfqs(rfqs: list[dict[str, Any]], *, fmt: ExportFormat = "csv") -> tuple[bytes, str, str]:
    """Optional RFQ register export (used by the dashboard/export tooling)."""
    headers = [
        "RFQ code",
        "Title",
        "Item",
        "Quantity",
        "Unit",
        "Deadline",
        "Status",
        "Vendors",
        "Quotes",
        "Lowest landed cost",
    ]
    rows = [
        [
            rfq.get("rfq_code"),
            rfq.get("title"),
            rfq.get("item_name"),
            rfq.get("quantity"),
            rfq.get("unit"),
            rfq.get("deadline"),
            rfq.get("status"),
            rfq.get("vendor_count"),
            rfq.get("quote_count"),
            rfq.get("lowest_landed_cost"),
        ]
        for rfq in rfqs
    ]
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    if fmt == "xlsx":
        return (
            _xlsx_bytes(headers, rows, sheet_title="RFQs", money_columns={9}),
            f"vendora-rfqs-{stamp}.xlsx",
            XLSX_MEDIA_TYPE,
        )
    return _csv_bytes(headers, rows), f"vendora-rfqs-{stamp}.csv", CSV_MEDIA_TYPE


__all__ = ["export_purchase_orders", "export_rfq_comparison", "export_rfqs"]
