"""Request schemas for the AI voice procurement API.

Responses are returned as plain dictionaries built by `app.services.voice_service`
(they already contain masked phone numbers only); the frontend mirrors these shapes in
`src/types/voice.ts`.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

VoiceLanguage = Literal["en-IN", "hi-IN", "hinglish"]
BuyerDecision = Literal["APPROVED", "DECLINED", "CALL_LATER"]


class CampaignCreate(BaseModel):
    rfq_id: uuid.UUID
    vendor_ids: list[uuid.UUID] = Field(min_length=1, max_length=25)
    buyer_phone: str | None = Field(default=None, max_length=24)
    language: VoiceLanguage | None = None
    max_vendors: int = Field(default=3, ge=1, le=25)
    target_unit_price: Decimal | None = Field(default=None, ge=0)
    #: Buyer requirements saved on the existing RFQ (delivery location, payment preference…).
    requirements: dict[str, Any] | None = None


class CampaignStart(BaseModel):
    #: Must be true. Starting a campaign is the explicit authorisation to place calls.
    confirm: bool = False


class CampaignCancel(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class BuyerDecisionIn(BaseModel):
    decision: BuyerDecision
    notes: str | None = Field(default=None, max_length=1000)


class ConferenceAiIn(BaseModel):
    enabled: bool | None = None
    muted: bool | None = None


class ConferenceSpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class PhoneRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=24)


class PhoneVerify(BaseModel):
    code: str = Field(min_length=4, max_length=8)


class QuotationVerify(BaseModel):
    #: field name → evidence (document reference, GSTIN match, written quote…)
    fields: dict[str, str] = Field(min_length=1)


class NegotiationCreate(BaseModel):
    event_type: Literal[
        "PRICE_PROPOSED",
        "PRICE_AGREED",
        "QUANTITY_CHANGED",
        "DELIVERY_CHANGED",
        "PAYMENT_CHANGED",
        "WARRANTY_CHANGED",
        "OTHER_TERM_CHANGED",
    ]
    field_name: str = Field(min_length=1, max_length=64)
    previous_value: str | None = Field(default=None, max_length=255)
    new_value: str | None = Field(default=None, max_length=255)
    proposed_by: Literal["AI_AGENT", "VENDOR", "BUYER"] = "BUYER"
    accepted: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)


class SimulateCall(BaseModel):
    """Mock-provider only: a scripted vendor and buyer reply (flagged `is_simulated`)."""

    vendor_script: list[str] | None = Field(default=None, max_length=20)
    buyer_reply: str | None = Field(default=None, max_length=500)


__all__ = [
    "BuyerDecisionIn",
    "CampaignCancel",
    "CampaignCreate",
    "CampaignStart",
    "ConferenceAiIn",
    "ConferenceSpeakIn",
    "NegotiationCreate",
    "PhoneRequest",
    "PhoneVerify",
    "QuotationVerify",
    "SimulateCall",
]
