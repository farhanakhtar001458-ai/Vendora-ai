"""Quote ingestion and serialisation schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.enums import DispatchChannel, QuoteStatus


class QuoteCreate(BaseModel):
    vendor_id: uuid.UUID
    unit_price: float = Field(gt=0, le=10_000_000)
    gst_percent: float = Field(default=18, ge=0, le=28)
    freight_cost: float = Field(default=0, ge=0, le=10_000_000)
    credit_days: int = Field(default=0, ge=0, le=365)
    delivery_days: int = Field(default=7, ge=0, le=365)
    validity_date: date | None = None
    raw_text: str | None = Field(default=None, max_length=20_000)


class QuoteIngestText(BaseModel):
    rfq_id: uuid.UUID
    vendor_id: uuid.UUID
    raw_text: str = Field(min_length=3, max_length=20_000)
    source_channel: DispatchChannel = DispatchChannel.WHATSAPP


class QuoteStatusUpdate(BaseModel):
    status: QuoteStatus

    @field_validator("status")
    @classmethod
    def _allowed(cls, value: QuoteStatus) -> QuoteStatus:
        allowed = {QuoteStatus.SHORTLISTED, QuoteStatus.REJECTED, QuoteStatus.SELECTED}
        if value not in allowed:
            raise ValueError("status must be SHORTLISTED, REJECTED or SELECTED")
        return value


class QuoteOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    rfq_id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    vendor_rating: float | None = None
    unit_price: float
    quantity: float | None = None
    gst_percent: float
    freight_cost: float
    subtotal: float
    gst_amount: float
    total_landed_cost: float
    credit_days: int
    delivery_days: int
    validity_date: date | None = None
    ai_score: float
    confidence_score: float
    anomalies: list[dict] = Field(default_factory=list)
    raw_text: str | None = None
    raw_file_key: str | None = None
    raw_file_name: str | None = None
    has_file: bool = False
    status: QuoteStatus
    source_channel: DispatchChannel
    created_at: datetime

    @field_validator(
        "unit_price",
        "gst_percent",
        "freight_cost",
        "subtotal",
        "gst_amount",
        "total_landed_cost",
        "ai_score",
        "confidence_score",
        mode="before",
    )
    @classmethod
    def _numbers(cls, value: object) -> float:
        if value is None:
            return 0.0
        return float(Decimal(str(value)))

    @field_validator("quantity", mode="before")
    @classmethod
    def _optional_quantity(cls, value: object) -> float | None:
        if value is None:
            return None
        return float(Decimal(str(value)))

    @field_validator("vendor_rating", mode="before")
    @classmethod
    def _rating(cls, value: object) -> float | None:
        return None if value is None else float(Decimal(str(value)))


class QuoteFileOut(BaseModel):
    download_url: str
    expires_in: int
    storage_backend: str


class UploadNote(BaseModel):
    note: str | None = Field(default=None, max_length=500)
