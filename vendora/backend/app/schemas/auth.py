"""Authentication schemas: register, login, refresh, session."""

from __future__ import annotations

import re

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.org import OrganizationOut, UserOut


class RegisterRequest(BaseModel):
    org_name: str = Field(min_length=2, max_length=200)
    gstin: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=1000)
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    currency: str = Field(default="INR", min_length=3, max_length=8)
    approval_threshold_amount: float = Field(default=200000.0, ge=0, le=1_000_000_000)

    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("Password must contain at least one letter and one digit")
        return value

    @field_validator("gstin")
    @classmethod
    def _gstin_shape(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if cleaned and len(cleaned) != 15:
            raise ValueError("GSTIN must be 15 characters")
        return cleaned or None

    @field_validator("currency")
    @classmethod
    def _currency_upper(cls, value: str) -> str:
        return value.strip().upper()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=10)


class AuthSession(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
    organization: OrganizationOut


class MeResponse(BaseModel):
    user: UserOut
    organization: OrganizationOut
