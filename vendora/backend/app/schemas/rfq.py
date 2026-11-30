"""RFQ, dispatch and comparison schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.enums import DispatchChannel, RfqStatus


def _as_float(value: object) -> float | None:
    if value is None:
        return None
    return float(Decimal(str(value)))


class RfqCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    item_name: str = Field(min_length=2, max_length=200)
    quantity: float = Field(gt=0, le=100_000_000)
    unit: str = Field(min_length=1, max_length=24)
    specs: str | None = Field(default=None, max_length=4000)
    target_budget: float | None = Field(default=None, ge=0)
    deadline: date
    vendor_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)
    channels: DispatchChannel = DispatchChannel.BOTH
    dispatch_now: bool = True

    @field_validator("unit")
    @classmethod
    def _unit_upper(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("channels")
    @classmethod
    def _channel_allowed(cls, value: DispatchChannel) -> DispatchChannel:
        if value == DispatchChannel.MANUAL:
            raise ValueError("channels must be EMAIL, WHATSAPP or BOTH")
        return value

    @model_validator(mode="after")
    def _unique_vendors(self) -> RfqCreate:
        if len(set(self.vendor_ids)) != len(self.vendor_ids):
            raise ValueError("vendor_ids must be unique")
        return self


class RfqUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    item_name: str | None = Field(default=None, min_length=2, max_length=200)
    quantity: float | None = Field(default=None, gt=0, le=100_000_000)
    unit: str | None = Field(default=None, min_length=1, max_length=24)
    specs: str | None = Field(default=None, max_length=4000)
    target_budget: float | None = Field(default=None, ge=0)
    deadline: date | None = None
    vendor_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=10)
    channels: DispatchChannel | None = None

    @field_validator("unit")
    @classmethod
    def _unit_upper(cls, value: str | None) -> str | None:
        return value.strip().upper() if value is not None else None

    @field_validator("channels")
    @classmethod
    def _channel_allowed(cls, value: DispatchChannel | None) -> DispatchChannel | None:
        if value == DispatchChannel.MANUAL:
            raise ValueError("channels must be EMAIL, WHATSAPP or BOTH")
        return value

    @model_validator(mode="after")
    def _unique_vendors(self) -> RfqUpdate:
        if self.vendor_ids is not None and len(set(self.vendor_ids)) != len(self.vendor_ids):
            raise ValueError("vendor_ids must be unique")
        return self


class RfqOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    created_by: uuid.UUID
    created_by_name: str
    rfq_code: str
    title: str
    item_name: str
    quantity: float
    unit: str
    specs: str | None = None
    target_budget: float | None = None
    deadline: date
    status: RfqStatus
    dispatched_at: datetime | None = None
    created_at: datetime
    vendor_count: int = 0
    quote_count: int = 0
    lowest_landed_cost: float | None = None
    target_currency: str = "INR"


class RfqVendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    vendor_email: str | None = None
    vendor_whatsapp: str | None = None
    dispatch_channel: DispatchChannel
    dispatch_status: str
    dispatched_at: datetime | None = None
    last_error: str | None = None


class DispatchRequest(BaseModel):
    channels: DispatchChannel | None = None
    vendor_ids: list[uuid.UUID] | None = None


class DispatchResultItem(BaseModel):
    vendor_id: uuid.UUID
    channel: str
    status: str
    reference: str | None = None
    error: str | None = None


class DispatchResponse(BaseModel):
    rfq: RfqOut
    dispatched: list[DispatchResultItem]


class CancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AnomalyOut(BaseModel):
    code: str
    severity: str
    message: str


class ScoreBreakdownOut(BaseModel):
    cost: float
    delivery: float
    rating: float
    credit: float


class ComparisonRowOut(BaseModel):
    quote_id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    vendor_rating: float
    unit_price: float
    quantity: float
    freight_cost: float
    gst_percent: float
    gst_amount: float
    total_landed_cost: float
    credit_days: int
    delivery_days: int
    validity_date: date | None = None
    ai_score: float
    confidence_score: float
    anomalies: list[AnomalyOut] = Field(default_factory=list)
    rank: int
    is_lowest_landed_cost: bool
    is_best_score: bool
    savings_vs_highest: float
    scores: ScoreBreakdownOut


class ComparisonWeights(BaseModel):
    landed_cost: float = 0.5
    delivery: float = 0.25
    rating: float = 0.15
    credit: float = 0.1


class ComparisonOut(BaseModel):
    rfq: RfqOut
    rows: list[ComparisonRowOut]
    lowest_landed_cost: float | None = None
    highest_landed_cost: float | None = None
    potential_savings: float = 0.0
    savings_percent: float = 0.0
    target_budget: float | None = None
    weights: ComparisonWeights = Field(default_factory=ComparisonWeights)


class NegotiationDraftOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    rfq_id: uuid.UUID
    quote_id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    channel: DispatchChannel
    tone: str
    subject: str
    message_body: str
    target_price: float | None = None
    status: str
    sent_at: datetime | None = None
    created_at: datetime


class NegotiationDraftRequest(BaseModel):
    tone: str = Field(default="ENGLISH", pattern="^(ENGLISH|HINGLISH)$")
    top_n: int = Field(default=3, ge=1, le=5)
    quote_ids: list[uuid.UUID] | None = None


class NegotiationDraftResponse(BaseModel):
    drafts: list[NegotiationDraftOut]


class RfqDetailOut(BaseModel):
    rfq: RfqOut
    vendors: list[RfqVendorOut]
    quotes: list[Any]


__all__ = [
    "AnomalyOut",
    "CancelRequest",
    "ComparisonOut",
    "ComparisonRowOut",
    "DispatchRequest",
    "DispatchResponse",
    "NegotiationDraftOut",
    "NegotiationDraftRequest",
    "NegotiationDraftResponse",
    "RfqCreate",
    "RfqDetailOut",
    "RfqOut",
    "RfqUpdate",
    "RfqVendorOut",
    "ScoreBreakdownOut",
    "_as_float",
]
