"""Vendor directory schemas."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_WHATSAPP_RE = re.compile(r"^\+?[1-9]\d{7,14}$")


def _clean_gstin(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().upper()
    if cleaned and len(cleaned) != 15:
        raise ValueError("GSTIN must be 15 characters")
    return cleaned or None


def _clean_whatsapp(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not cleaned:
        return None
    if not _WHATSAPP_RE.match(cleaned):
        raise ValueError("WhatsApp number must include country code and digits only (e.g. +919820011001)")
    return cleaned


AVAILABILITY_STATUSES = ("AVAILABLE", "BUSY", "UNAVAILABLE")


def _clean_availability(value: str | None) -> str | None:
    if value is None or not str(value).strip():
        return None
    cleaned = str(value).strip().upper()
    if cleaned not in AVAILABILITY_STATUSES:
        raise ValueError(f"availability_status must be one of {', '.join(AVAILABILITY_STATUSES)}")
    return cleaned


class VendorBase(BaseModel):
    company_name: str = Field(min_length=2, max_length=200)
    contact_name: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    whatsapp_number: str | None = Field(default=None, max_length=32)
    gstin: str | None = Field(default=None, max_length=20)
    category: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    rating: float = Field(default=3.5, ge=0, le=5)
    avg_delivery_days: int = Field(default=10, ge=0, le=365)
    #: Voice procurement. The number is encrypted at rest and only ever returned masked.
    phone: str | None = Field(default=None, max_length=24)
    #: The vendor's permission to be called by the AI. Without it the vendor is excluded.
    voice_consent: bool = False
    min_order_quantity: Decimal | None = Field(default=None, ge=0)
    availability_status: str | None = Field(default=None, max_length=24)

    @field_validator("availability_status", mode="before")
    @classmethod
    def _availability(cls, value: str | None) -> str | None:
        return _clean_availability(value)

    @field_validator("gstin", mode="before")
    @classmethod
    def _gstin_shape(cls, value: str | None) -> str | None:
        return _clean_gstin(value)

    @field_validator("whatsapp_number", mode="before")
    @classmethod
    def _normalise_whatsapp(cls, value: str | None) -> str | None:
        return _clean_whatsapp(value)


class VendorCreate(VendorBase):
    pass


class VendorUpdate(BaseModel):
    company_name: str | None = Field(default=None, min_length=2, max_length=200)
    contact_name: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    whatsapp_number: str | None = Field(default=None, max_length=32)
    gstin: str | None = Field(default=None, max_length=20)
    category: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    rating: float | None = Field(default=None, ge=0, le=5)
    avg_delivery_days: int | None = Field(default=None, ge=0, le=365)
    is_archived: bool | None = None
    phone: str | None = Field(default=None, max_length=24)
    voice_consent: bool | None = None
    min_order_quantity: Decimal | None = Field(default=None, ge=0)
    availability_status: str | None = Field(default=None, max_length=24)

    @field_validator("availability_status", mode="before")
    @classmethod
    def _availability(cls, value: str | None) -> str | None:
        return _clean_availability(value)

    @field_validator("gstin", mode="before")
    @classmethod
    def _gstin_shape(cls, value: str | None) -> str | None:
        return _clean_gstin(value)

    @field_validator("whatsapp_number", mode="before")
    @classmethod
    def _normalise_whatsapp(cls, value: str | None) -> str | None:
        return _clean_whatsapp(value)


class VendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    org_id: uuid.UUID
    company_name: str
    contact_name: str | None = None
    email: EmailStr | None = None
    whatsapp_number: str | None = None
    gstin: str | None = None
    category: str | None = None
    city: str | None = None
    rating: float
    avg_delivery_days: int
    is_archived: bool
    created_at: datetime
    #: Voice procurement (masked only — the clear-text number is never returned).
    phone_masked: str | None = None
    voice_consent: bool = False
    voice_consent_at: datetime | None = None
    min_order_quantity: float | None = None
    availability_status: str | None = None

    @field_validator("min_order_quantity", mode="before")
    @classmethod
    def _decimal_moq(cls, value: object) -> float | None:
        return float(Decimal(str(value))) if value is not None else None

    @field_validator("rating", mode="before")
    @classmethod
    def _decimal_rating(cls, value: object) -> float:
        return float(Decimal(str(value))) if value is not None else 0.0


class VendorCategories(BaseModel):
    items: list[str]
