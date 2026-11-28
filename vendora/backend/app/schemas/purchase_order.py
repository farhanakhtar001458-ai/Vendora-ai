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


class PurchaseOrderDetailOut(BaseModel):
    po: PurchaseOrderOut
    quote: dict
    vendor: dict
    rfq: dict


class PoCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
