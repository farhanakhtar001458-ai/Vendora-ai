"""Purchase order schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.enums import PoStatus


class PurchaseOrderCreate(BaseModel):
    rfq_id: uuid.UUID
    quote_id: uuid.UUID
    notes: str | None = Field(default=None, max_length=1000)


class ApproveRequest(BaseModel):
    confirm: bool = False


class PurchaseOrderOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    po_number: str
    rfq_id: uuid.UUID
    rfq_code: str
    rfq_title: str
    winning_quote_id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    total_amount: float
    status: PoStatus
    pdf_storage_key: str | None = None
    has_pdf: bool = False
    approved_by: uuid.UUID | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    created_at: datetime

    @field_validator("total_amount", mode="before")
    @classmethod
    def _amount(cls, value: object) -> float:
        return float(Decimal(str(value))) if value is not None else 0.0


class PoPdfOut(BaseModel):
    download_url: str
    expires_in: int
    storage_backend: str
    filename: str


class PoQuoteOut(BaseModel):
    """The winning quote as it appears on the purchase order."""

    id: str
    vendor_id: str
    vendor_name: str
    unit_price: float
    gst_percent: float
    freight_cost: float
    subtotal: float
    gst_amount: float
    total_landed_cost: float
    credit_days: int
    delivery_days: int
    validity_date: str | None = None
    ai_score: float
    confidence_score: float
    raw_file_name: str | None = None


class PoVendorOut(BaseModel):
    id: str
    company_name: str
    contact_name: str | None = None
    email: str | None = None
    whatsapp_number: str | None = None
    gstin: str | None = None
    city: str | None = None
    category: str | None = None
    rating: float


class PoRfqOut(BaseModel):
    id: str
    rfq_code: str
    title: str
    item_name: str
    quantity: float
    unit: str
    deadline: str
    specs: str | None = None


class PurchaseOrderDetailOut(BaseModel):
    """Typed nested payload — the web client renders all four blocks."""

    po: PurchaseOrderOut
    quote: PoQuoteOut
    vendor: PoVendorOut
    rfq: PoRfqOut


class PoCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
