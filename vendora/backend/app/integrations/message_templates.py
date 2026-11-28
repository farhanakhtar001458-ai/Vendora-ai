"""HTML/text templates for Vendora outbound messages (navy + blue identity)."""

from __future__ import annotations

from typing import Any

NAVY = "#0F172A"
BLUE = "#2563EB"
BORDER = "#E2E8F0"
MUTED = "#94A3B8"
SECONDARY = "#475569"


def _inr(value: Any) -> str:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"₹{amount:,.2f}"


def _row(label: str, value: str, mono: bool = False) -> str:
    family = "font-family:'JetBrains Mono',ui-monospace,monospace;" if mono else ""
    return (
        f'<tr><td style="padding:8px 12px;color:{SECONDARY};font-size:12px;'
        f'border-bottom:1px solid {BORDER}">{label}</td>'
        f'<td style="padding:8px 12px;color:{NAVY};font-size:13px;{family}'
        f'border-bottom:1px solid {BORDER}">{value}</td></tr>'
    )


def wrap_email(*, title: str, body_html: str, footer: str = "Generated via Vendora") -> str:
    return f"""<!doctype html>
<html><body style="margin:0;padding:24px;background:#F8FAFC;font-family:Inter,Arial,Helvetica,sans-serif">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;margin:0 auto">
    <tr><td style="padding:0 0 16px">
      <span style="display:inline-block;background:{NAVY};color:#fff;font-weight:600;
        font-size:12px;letter-spacing:.08em;text-transform:uppercase;padding:6px 10px;
        border-radius:6px">Vendora</span>
      <span style="margin-left:10px;color:{SECONDARY};font-size:13px">Procurement</span>
    </td></tr>
    <tr><td style="background:#FFFFFF;border:1px solid {BORDER};border-radius:12px;padding:24px">
      <h1 style="margin:0 0 16px;color:{NAVY};font-size:18px;font-weight:600">{title}</h1>
      {body_html}
    </td></tr>
    <tr><td style="padding:14px 4px 0;color:{MUTED};font-size:11px">{footer}</td></tr>
  </table>
</body></html>"""


def rfq_email(*, organization: str, rfq: Any, vendor_name: str) -> tuple[str, str, str]:
    """Return `(subject, text, html)` for an RFQ dispatch."""
    quantity = float(getattr(rfq, "quantity", 0) or 0)
    deadline = getattr(rfq, "deadline", "")
    subject = f"RFQ {rfq.rfq_code} · {rfq.item_name} · {quantity:,.0f} {rfq.unit}"
    text = (
        f"Hello {vendor_name},\n\n"
        f"{organization} invites your quotation.\n\n"
        f"RFQ reference: {rfq.rfq_code}\n"
        f"Item: {rfq.item_name}\n"
        f"Quantity: {quantity:,.2f} {rfq.unit}\n"
        f"Delivery deadline: {deadline}\n"
        f"Specifications: {getattr(rfq, 'specs', None) or 'As per standard grade'}\n\n"
        f"Please reply with your unit price, GST %, freight, credit period and delivery "
        f"lead time, quoting {rfq.rfq_code} in the subject line.\n\n"
        f"Regards,\nProcurement team · {organization}\nPowered by Vendora"
    )
    rows = "".join(
        [
            _row("RFQ reference", rfq.rfq_code, mono=True),
            _row("Item", rfq.item_name),
            _row("Quantity", f"{quantity:,.2f} {rfq.unit}"),
            _row("Deadline", str(deadline)),
            _row("Specifications", getattr(rfq, "specs", None) or "As per standard grade"),
        ]
    )
    body = (
        f'<p style="margin:0 0 16px;color:{SECONDARY};font-size:14px;line-height:22px">'
        f"{organization} invites your quotation for the requirement below.</p>"
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border:1px solid {BORDER};border-radius:8px;border-collapse:separate">{rows}</table>'
        f'<p style="margin:16px 0 0;color:{SECONDARY};font-size:13px;line-height:21px">'
        f"Reply with unit price, GST %, freight, credit period and delivery lead time, "
        f"quoting <strong>{rfq.rfq_code}</strong> in the subject line.</p>"
        f'<p style="margin:16px 0 0;padding:10px 12px;background:#EFF6FF;border-radius:8px;'
        f'color:{BLUE};font-size:13px">Fastest quotes get first consideration.</p>'
    )
    return subject, text, wrap_email(title="Request for quotation", body_html=body)


def counter_offer_email(*, organization: str, subject: str, body_text: str) -> tuple[str, str, str]:
    safe_body = body_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
    html = wrap_email(
        title="Counter-offer",
        body_html=(
            f'<div style="color:{SECONDARY};font-size:14px;line-height:23px">{safe_body}</div>'
        ),
        footer=f"{organization} · Generated via Vendora",
    )
    return subject, body_text, html


def po_email(*, organization: str, po: Any, vendor_name: str) -> tuple[str, str, str]:
    subject = f"Purchase Order {po.po_number} · {organization}"
    text = (
        f"Dear {vendor_name},\n\n"
        f"Please find attached purchase order {po.po_number}.\n"
        f"Total order value: {_inr(getattr(po, 'total_amount', 0))}\n\n"
        f"Kindly acknowledge receipt and confirm the delivery schedule.\n\n"
        f"Regards,\nProcurement team · {organization}\nPowered by Vendora"
    )
    body = (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="border:1px solid {BORDER};border-radius:8px;border-collapse:separate">'
        + _row("PO number", po.po_number, mono=True)
        + _row("Order value", _inr(getattr(po, "total_amount", 0)), mono=True)
        + "</table>"
        f'<p style="margin:16px 0 0;color:{SECONDARY};font-size:13px">'
        f"The GST-compliant purchase order is attached as a PDF.</p>"
    )
    return subject, text, wrap_email(title="Purchase order issued", body_html=body)


def whatsapp_rfq(*, organization: str, rfq: Any) -> str:
    quantity = float(getattr(rfq, "quantity", 0) or 0)
    return (
        f"*RFQ {rfq.rfq_code}* · {organization}\n"
        f"{rfq.item_name}\n"
        f"Qty: {quantity:,.2f} {rfq.unit}\n"
        f"Deadline: {getattr(rfq, 'deadline', '')}\n"
        f"Please share unit price, GST %, freight, credit days and delivery time. "
        f"Quote ref: {rfq.rfq_code}"
    )


def whatsapp_po(*, organization: str, po: Any) -> str:
    return (
        f"Purchase Order *{po.po_number}* issued by {organization}.\n"
        f"Order value: {_inr(getattr(po, 'total_amount', 0))}\n"
        f"The PDF has been emailed to you. Please acknowledge."
    )


__all__ = [
    "counter_offer_email",
    "po_email",
    "rfq_email",
    "whatsapp_po",
    "whatsapp_rfq",
    "wrap_email",
]
