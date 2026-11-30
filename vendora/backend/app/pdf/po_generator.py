"""GST-compliant Purchase Order PDF generation (ReportLab).

Layout is deterministic (no clocks other than the document date, no external
assets) so generated documents are reproducible and testable. Uses Vendora's
`#0F172A` + `#2563EB` identity with a subtle "Generated via Vendora" footer.
"""

from __future__ import annotations

import html
import io
import logging
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.pdf.inr_words import inr_grouped, inr_words

logger = logging.getLogger("vendora.pdf")

NAVY = colors.HexColor("#0F172A")
BLUE = colors.HexColor("#2563EB")
BORDER = colors.HexColor("#E2E8F0")
CANVAS = colors.HexColor("#F8FAFC")
SECONDARY = colors.HexColor("#475569")
MUTED = colors.HexColor("#94A3B8")
SUCCESS = colors.HexColor("#059669")

PAGE_SIZE = A4
MARGIN = 16 * mm


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "brand": ParagraphStyle(
            "VendoraBrand",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=15,
            textColor=colors.white,
            leading=18,
        ),
        "brand_sub": ParagraphStyle(
            "VendoraBrandSub",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            textColor=colors.HexColor("#CBD5E1"),
            leading=10,
        ),
        "title": ParagraphStyle(
            "Title",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=16,
            textColor=NAVY,
            leading=20,
            alignment=TA_RIGHT,
        ),
        "title_sub": ParagraphStyle(
            "TitleSub",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            textColor=SECONDARY,
            leading=12,
            alignment=TA_RIGHT,
        ),
        "section": ParagraphStyle(
            "Section",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            textColor=SECONDARY,
            leading=10,
        ),
        "body": ParagraphStyle(
            "Body",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9,
            textColor=NAVY,
            leading=13,
        ),
        "small": ParagraphStyle(
            "Small",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            textColor=SECONDARY,
            leading=11,
        ),
        "cell": ParagraphStyle(
            "Cell",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            textColor=NAVY,
            leading=12,
        ),
        "cell_right": ParagraphStyle(
            "CellRight",
            parent=base["Normal"],
            fontName="Courier",
            fontSize=8,
            textColor=NAVY,
            leading=12,
            alignment=TA_RIGHT,
        ),
        "head": ParagraphStyle(
            "Head",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7,
            textColor=SECONDARY,
            leading=9,
        ),
        "head_right": ParagraphStyle(
            "HeadRight",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7,
            textColor=SECONDARY,
            leading=9,
            alignment=TA_RIGHT,
        ),
    }


def _get(source: Any, name: str, default: Any = None) -> Any:
    value = getattr(source, name, default) if source is not None else default
    return default if value is None else value


def _esc(value: Any) -> str:
    """Escape dynamic text for ReportLab's XML-based Paragraph parser."""
    return html.escape(str(value if value is not None else ""), quote=True)


def _money(value: Any) -> str:
    try:
        return f"Rs. {inr_grouped(value)}"
    except Exception:  # pragma: no cover - defensive
        return "Rs. 0.00"


def _qty(value: Decimal) -> str:
    """Quantities without exponent notation or trailing zeros: 1200.000 -> 1,200."""
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    whole, _, fraction = text.partition(".")
    whole = f"{int(whole):,}" if whole.lstrip("-").isdigit() else whole
    return f"{whole}.{fraction}" if fraction else whole


def _norm_id(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "", str(value or "PO"))


def _split_address(address: str, width: int = 52) -> list[str]:
    words = str(address or "").replace("\n", " ").split()
    lines: list[str] = []
    current = ""
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines or ["Address not on record"]


def _tax_split(gst_percent: Decimal) -> tuple[Decimal, Decimal]:
    half = (gst_percent / Decimal("2")).quantize(Decimal("0.01"))
    return half, half


def _build_story(
    *,
    po: Any,
    rfq: Any,
    quote: Any,
    vendor: Any,
    organization: Any,
    approver_name: str | None,
) -> list[Any]:
    styles = _styles()
    story: list[Any] = []

    po_number = _get(po, "po_number", "VND-PO-0000-0000")
    rfq_code = _get(rfq, "rfq_code", "—")
    rfq_title = _get(rfq, "title", "")
    item_name = _get(rfq, "item_name", _get(quote, "item_name", "Item"))
    unit = _get(rfq, "unit", "NOS")
    quantity = Decimal(str(_get(rfq, "quantity", _get(quote, "quantity", 0))))
    unit_price = Decimal(str(_get(quote, "unit_price", 0)))
    freight = Decimal(str(_get(quote, "freight_cost", 0)))
    gst_percent = Decimal(str(_get(quote, "gst_percent", 18)))
    credit_days = int(_get(quote, "credit_days", 0))
    delivery_days = int(_get(quote, "delivery_days", 7))
    total = Decimal(str(_get(po, "total_amount", 0)))

    goods_value = (unit_price * quantity).quantize(Decimal("0.01"))
    taxable = (goods_value + freight).quantize(Decimal("0.01"))
    gst_amount = (total - taxable).quantize(Decimal("0.01"))
    if gst_amount < 0:
        gst_amount = (taxable * gst_percent / Decimal("100")).quantize(Decimal("0.01"))
    cgst, sgst = _tax_split(gst_percent) if gst_amount else (Decimal("0"), Decimal("0"))
    cgst_amount = (gst_amount / 2).quantize(Decimal("0.01"))
    sgst_amount = (gst_amount - cgst_amount).quantize(Decimal("0.01"))

    issued_on = _get(po, "approved_at", None) or _get(po, "created_at", None) or date.today()
    issued_date = issued_on.strftime("%d %b %Y") if hasattr(issued_on, "strftime") else str(issued_on)
    expected_delivery = date.today() + timedelta(days=max(delivery_days, 1))

    # ---- Header band -------------------------------------------------------
    org_name = _esc(_get(organization, "name", "Buyer organisation"))
    vendor_company = _esc(_get(vendor, "company_name", "Vendor"))
    header = Table(
        [
            [
                Paragraph(
                    "VENDORA<br/><font size=7.5 color='#CBD5E1'>PURCHASE ORDER</font>",
                    styles["brand"],
                ),
                Paragraph(
                    f"{_esc(po_number)}<br/><font size=8 color='#CBD5E1'>{_esc(issued_date)}</font>",
                    ParagraphStyle(
                        "HeadPo",
                        parent=styles["title"],
                        fontSize=12,
                        textColor=colors.white,
                        leading=16,
                    ),
                ),
            ]
        ],
        colWidths=[95 * mm, 83 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 12),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ]
        )
    )
    story.append(header)
    story.append(Spacer(1, 8))

    # ---- Buyer / vendor blocks --------------------------------------------
    buyer_lines = [f"<b>{org_name}</b>"]
    buyer_lines += [_esc(line) for line in _split_address(_get(organization, "address", ""))]
    buyer_lines.append(f"GSTIN: {_esc(_get(organization, 'gstin', 'Not provided'))}")

    vendor_lines = [f"<b>{vendor_company}</b>"]
    if _get(vendor, "contact_name"):
        vendor_lines.append(f"Attn: {_esc(_get(vendor, 'contact_name'))}")
    vendor_lines += [
        _esc(line) for line in _split_address(_get(vendor, "city", "") or _get(vendor, "company_name", ""))
    ]
    if _get(vendor, "email"):
        vendor_lines.append(_esc(_get(vendor, "email")))
    if _get(vendor, "whatsapp_number"):
        vendor_lines.append(f"WA: {_esc(_get(vendor, 'whatsapp_number'))}")
    vendor_lines.append(f"GSTIN: {_esc(_get(vendor, 'gstin', 'Not provided'))}")

    specs_text = _esc(str(_get(rfq, "specs", "") or "As per quotation")[:180])
    meta_rows = [
        [Paragraph("BUYER", styles["section"]), Paragraph("SUPPLIER", styles["section"])],
        [
            Paragraph("<br/>".join(buyer_lines), styles["small"]),
            Paragraph("<br/>".join(vendor_lines), styles["small"]),
        ],
        [
            Paragraph(
                f"<b>RFQ reference</b> {_esc(rfq_code)}<br/><b>Item</b> {_esc(item_name)}<br/>"
                f"<b>Specifications</b> {specs_text}",
                styles["small"],
            ),
            Paragraph(
                f"<b>Payment terms</b> {credit_days} days from invoice date<br/>"
                f"<b>Delivery</b> {delivery_days} days · expected by "
                f"{expected_delivery.strftime('%d %b %Y')}<br/>"
                f"<b>Prepared by</b> {_esc(approver_name or 'Procurement team')}",
                styles["small"],
            ),
        ],
    ]
    meta = Table(meta_rows, colWidths=[89 * mm, 89 * mm])
    meta.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, 0), CANVAS),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta)
    story.append(Spacer(1, 12))

    # ---- Line items --------------------------------------------------------
    header_cells = [
        Paragraph("#", styles["head"]),
        Paragraph("DESCRIPTION OF GOODS", styles["head"]),
        Paragraph("HSN", styles["head"]),
        Paragraph("QTY", styles["head_right"]),
        Paragraph("UNIT", styles["head"]),
        Paragraph("RATE", styles["head_right"]),
        Paragraph("GOODS VALUE", styles["head_right"]),
    ]
    rows: list[list[Any]] = [header_cells]
    rows.append(
        [
            Paragraph("1", styles["cell"]),
            Paragraph(
                f"{_esc(item_name)}<br/><font size=7 color='#475569'>{_esc(rfq_title)}</font>",
                styles["cell"],
            ),
            Paragraph("—", styles["cell"]),
            Paragraph(_qty(quantity), styles["cell_right"]),
            Paragraph(_esc(unit), styles["cell"]),
            Paragraph(_money(unit_price), styles["cell_right"]),
            Paragraph(_money(goods_value), styles["cell_right"]),
        ]
    )
    items = Table(
        rows, colWidths=[9 * mm, 68 * mm, 12 * mm, 19 * mm, 13 * mm, 26 * mm, 31 * mm], repeatRows=1
    )
    items.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), CANVAS),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, BORDER),
                ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(items)
    story.append(Spacer(1, 8))

    # ---- Totals ------------------------------------------------------------
    totals_rows = [
        [Paragraph("Goods value", styles["small"]), Paragraph(_money(goods_value), styles["cell_right"])],
        [Paragraph("Freight", styles["small"]), Paragraph(_money(freight), styles["cell_right"])],
        [Paragraph("Taxable value", styles["small"]), Paragraph(_money(taxable), styles["cell_right"])],
        [
            Paragraph(f"CGST @ {cgst}%", styles["small"]),
            Paragraph(_money(cgst_amount), styles["cell_right"]),
        ],
        [
            Paragraph(f"SGST @ {sgst}%", styles["small"]),
            Paragraph(_money(sgst_amount), styles["cell_right"]),
        ],
        [
            Paragraph(
                f"<b>TOTAL PAYABLE</b> <font size=7 color='#475569'>incl. GST {gst_percent}%</font>",
                styles["cell"],
            ),
            Paragraph(
                f"<b>{_money(total)}</b>",
                ParagraphStyle(
                    "Total", parent=styles["cell_right"], fontSize=10, textColor=NAVY, alignment=TA_RIGHT
                ),
            ),
        ],
    ]
    totals = Table(totals_rows, colWidths=[52 * mm, 44 * mm], hAlign="RIGHT")
    totals.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
                ("LINEBELOW", (0, 0), (-1, -2), 0.4, BORDER),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#ECFDF5")),
                ("TEXTCOLOR", (1, -1), (1, -1), SUCCESS),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )

    amount_words = Paragraph(f"<b>Amount in words:</b> {inr_words(total)}", styles["small"])
    story.append(KeepTogether([totals]))
    story.append(Spacer(1, 6))
    story.append(amount_words)
    story.append(Spacer(1, 12))

    # ---- Terms & signatures ------------------------------------------------
    terms = Paragraph(
        "<b>Terms &amp; conditions</b><br/>"
        f"1. This purchase order is issued against RFQ {_esc(rfq_code)} and supersedes prior verbal commitments.<br/>"
        f"2. Payment: {credit_days} days from the date of a valid GST invoice with e-way bill, where applicable.<br/>"
        f"3. Delivery within {delivery_days} days, on or before {expected_delivery.strftime('%d %b %Y')}; "
        "delays must be communicated in writing.<br/>"
        "4. Goods must be accompanied by the test/inspection certificate declared in the quotation.<br/>"
        f"5. GST at {gst_percent}% (CGST {cgst}% + SGST {sgst}%) is included in the total above.<br/>"
        "6. Any dispute is subject to the jurisdiction of the buyer's registered location.",
        styles["small"],
    )
    signature = Table(
        [
            [
                Paragraph(f"For <b>{org_name}</b>", styles["small"]),
                Paragraph(f"For <b>{vendor_company}</b>", styles["small"]),
            ],
            [
                Paragraph(
                    f"<br/><br/>__________________________<br/>"
                    f"{_esc(approver_name or 'Authorised signatory')}<br/>Authorised signatory",
                    styles["small"],
                ),
                Paragraph(
                    "<br/><br/>__________________________<br/>Supplier acknowledgement<br/>Date &amp; stamp",
                    styles["small"],
                ),
            ],
        ],
        colWidths=[89 * mm, 89 * mm],
    )
    signature.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(KeepTogether([terms, Spacer(1, 10), signature]))
    return story


def _draw_page(canvas_obj, doc, *, po_number: str, rfq_code: str) -> None:  # noqa: ANN001
    canvas_obj.saveState()
    width, height = PAGE_SIZE
    canvas_obj.setStrokeColor(BORDER)
    canvas_obj.setLineWidth(0.6)
    canvas_obj.line(MARGIN, 18 * mm, width - MARGIN, 18 * mm)
    canvas_obj.setFont("Helvetica", 7)
    canvas_obj.setFillColor(MUTED)
    canvas_obj.drawString(MARGIN, 13 * mm, f"{po_number} · RFQ {rfq_code}")
    canvas_obj.drawRightString(width - MARGIN, 13 * mm, "Generated via Vendora")
    canvas_obj.drawCentredString(width / 2, 13 * mm, f"Page {canvas_obj.getPageNumber()}")
    canvas_obj.restoreState()


async def generate_po_pdf(
    *,
    po: Any,
    rfq: Any,
    quote: Any,
    vendor: Any,
    organization: Any,
    approver_name: str | None = None,
    output_dir: Path | None = None,
) -> tuple[bytes, str]:
    """Render the PO to PDF bytes and return `(pdf_bytes, filename)`."""
    po_number = str(_get(po, "po_number", "VND-PO-0000-0000"))
    rfq_code = str(_get(rfq, "rfq_code", "—"))
    filename = f"{_norm_id(po_number)}.pdf"

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=24 * mm,
        title=f"Purchase Order {po_number}",
        author=str(_get(organization, "name", "Vendora")),
        subject=f"Purchase order against RFQ {rfq_code}",
        creator="Vendora",
    )
    story = _build_story(
        po=po,
        rfq=rfq,
        quote=quote,
        vendor=vendor,
        organization=organization,
        approver_name=approver_name,
    )
    doc.build(
        story,
        onFirstPage=lambda c, d: _draw_page(c, d, po_number=po_number, rfq_code=rfq_code),
        onLaterPages=lambda c, d: _draw_page(c, d, po_number=po_number, rfq_code=rfq_code),
    )
    pdf_bytes = buffer.getvalue()

    if output_dir is not None:
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / filename).write_bytes(pdf_bytes)
        except OSError:  # pragma: no cover - read-only filesystems
            logger.warning("po_pdf_could_not_be_persisted filename=%s", filename)

    logger.info("po_pdf_generated po=%s bytes=%s", po_number, len(pdf_bytes))
    return pdf_bytes, filename


__all__ = ["generate_po_pdf"]
