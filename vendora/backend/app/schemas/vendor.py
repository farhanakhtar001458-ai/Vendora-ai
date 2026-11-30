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

    @field_validator("rating", mode="before")
    @classmethod
    def _decimal_rating(cls, value: object) -> float:
        return float(Decimal(str(value))) if value is not None else 0.0


class VendorCategories(BaseModel):
    items: list[str]
