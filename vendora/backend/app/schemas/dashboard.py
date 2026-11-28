"""Dashboard KPI payloads."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.rfq import RfqOut


class SavingsPoint(BaseModel):
    label: str
    saved: float


class PendingApprovalItem(BaseModel):
    po_id: uuid.UUID
    po_number: str
    rfq_code: str
    vendor_name: str
    total_amount: float
    created_at: datetime
    status: str


class DashboardSummaryOut(BaseModel):
    active_rfqs: int = 0
    quotes_received: int = 0
    pending_approvals: int = 0
    total_po_value: float = 0.0
    approved_po_count: int = 0
    avg_savings_percent: float = 0.0
    savings_amount: float = 0.0
    vendors_count: int = 0
    currency: str = "INR"
    avg_quote_confidence: float = 0.0
    status_breakdown: dict[str, int] = Field(default_factory=dict)
    savings_series: list[SavingsPoint] = Field(default_factory=list)
    recent_rfqs: list[RfqOut] = Field(default_factory=list)
    pending_approval_items: list[PendingApprovalItem] = Field(default_factory=list)
