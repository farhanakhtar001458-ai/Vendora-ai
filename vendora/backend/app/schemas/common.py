"""Shared API building blocks: pagination envelopes, errors, helpers."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ListEnvelope(BaseModel, Generic[T]):
    """Uniform list response used by every collection endpoint."""

    items: list[T]
    total: int
    limit: int = 50
    offset: int = 0


class ErrorEnvelope(BaseModel):
    """Machine-readable error body returned for every non-2xx response."""

    detail: str
    code: str = "REQUEST_FAILED"
    fields: dict[str, str] | None = None


class OkResponse(BaseModel):
    ok: bool = True


class MessageResponse(BaseModel):
    message: str


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def page_bounds(limit: int | None, offset: int | None) -> tuple[int, int]:
    """Clamp pagination inputs to the contract bounds."""
    safe_limit = 50 if limit is None else max(1, min(int(limit), 200))
    safe_offset = 0 if offset is None else max(0, int(offset))
    return safe_limit, safe_offset


def envelope(items: list[T], total: int, limit: int, offset: int) -> ListEnvelope[T]:
    return ListEnvelope[T](items=items, total=total, limit=limit, offset=offset)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def compact_metadata(**kwargs: Any) -> dict[str, Any]:
    """Drop None values so audit metadata stays readable."""
    return {k: v for k, v in kwargs.items() if v is not None}


class HealthResponse(BaseModel):
    status: str = "ok"
    app: str
    version: str
    # Runtime configuration details are only exposed in development; in
    # production they are omitted so the endpoint reveals nothing.
    env: str | None = None
    mock_ai: bool | None = None
    mock_external: bool | None = None
    storage_backend: str | None = None
    timestamp: datetime


class ReadyResponse(BaseModel):
    status: str
    database: str
    redis: str
    detail: str | None = None


class MetaResponse(BaseModel):
    name: str
    version: str
    api_version: str
    currency_default: str = "INR"
    features: dict[str, Any] = Field(default_factory=dict)
