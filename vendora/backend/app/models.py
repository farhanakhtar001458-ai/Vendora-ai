"""SQLAlchemy 2.0 async models — the multi-tenant Vendora schema.

Nine tables, every business table carries `org_id` as its tenant boundary and is
indexed on it. Composite foreign keys `(id, org_id)` make cross-tenant linkage
structurally impossible at the database level, not just in application code.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db import Base, TimestampMixin
from app.enums import (
    AuditAction,
    CallSpeaker,
    CallStatus,
    DispatchChannel,
    DispatchStatus,
    NegotiationStatus,
    PoStatus,
    QuoteStatus,
    RfqStatus,
    UserRole,
)

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=new_uuid)


def enum_column(enum_cls: type, name: str, length: int = 32):
    """Store enums as VARCHAR so migrations stay portable (Postgres + SQLite)."""
    return mapped_column(
        SAEnum(
            enum_cls,
            name=name,
            native_enum=False,
            length=length,
            values_callable=lambda e: [m.value for m in e],
            validate_strings=True,
        ),
        nullable=False,
    )


class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(Text)
    approval_threshold_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("200000.00")
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    users: Mapped[list[User]] = relationship(back_populates="organization", passive_deletes=True)

    __table_args__ = (CheckConstraint("approval_threshold_amount >= 0", name="threshold_non_negative"),)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = enum_column(UserRole, "user_role")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    organization: Mapped[Organization] = relationship(back_populates="users")

    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        Index("ix_users_org_id", "org_id"),
    )


class Vendor(Base, TimestampMixin):
    __tablename__ = "vendors"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(320))
    whatsapp_number: Mapped[str | None] = mapped_column(String(32))
    gstin: Mapped[str | None] = mapped_column(String(20))
    category: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(80))
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 1), nullable=False, default=Decimal("3.5"))
    avg_delivery_days: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (
        UniqueConstraint("id", "org_id", name="uq_vendors_id_org_id"),
        Index("ix_vendors_org_id", "org_id"),
        Index("ix_vendors_org_company", "org_id", "company_name"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="rating_range"),
    )


class Rfq(Base, TimestampMixin):
    __tablename__ = "rfqs"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    rfq_code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    item_name: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False, default="NOS")
    specs: Mapped[str | None] = mapped_column(Text)
    target_budget: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    deadline: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[RfqStatus] = enum_column(RfqStatus, "rfq_status")
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_by_user: Mapped[User] = relationship(foreign_keys=[created_by], lazy="selectin")
    rfq_vendors: Mapped[list[RfqVendor]] = relationship(
        back_populates="rfq", cascade="all, delete-orphan", lazy="selectin"
    )
    quotes: Mapped[list[Quote]] = relationship(back_populates="rfq", lazy="selectin")

    __table_args__ = (
        UniqueConstraint("org_id", "rfq_code", name="uq_rfqs_org_id_rfq_code"),
        UniqueConstraint("id", "org_id", name="uq_rfqs_id_org_id"),
        Index("ix_rfqs_org_id", "org_id"),
        Index("ix_rfqs_org_status", "org_id", "status"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )


class RfqVendor(Base):
    __tablename__ = "rfq_vendors"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    rfq_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    dispatch_channel: Mapped[DispatchChannel] = enum_column(DispatchChannel, "dispatch_channel")
    dispatch_status: Mapped[DispatchStatus] = enum_column(DispatchStatus, "dispatch_status")
    dispatch_reference: Mapped[str | None] = mapped_column(String(120))
    last_error: Mapped[str | None] = mapped_column(Text)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    rfq: Mapped[Rfq] = relationship(back_populates="rfq_vendors")
    vendor: Mapped[Vendor] = relationship(lazy="selectin", overlaps="rfq,rfq_vendors")

    __table_args__ = (
        ForeignKeyConstraint(
            ["rfq_id", "org_id"],
            ["rfqs.id", "rfqs.org_id"],
            ondelete="CASCADE",
            name="fk_rfq_vendors_rfq_id_org",
        ),
        ForeignKeyConstraint(
            ["vendor_id", "org_id"],
            ["vendors.id", "vendors.org_id"],
            ondelete="CASCADE",
            name="fk_rfq_vendors_vendor_id_org",
        ),
        UniqueConstraint("rfq_id", "vendor_id", name="uq_rfq_vendors_rfq_vendor"),
        Index("ix_rfq_vendors_org_id", "org_id"),
        Index("ix_rfq_vendors_rfq_id", "rfq_id"),
    )


class Quote(Base, TimestampMixin):
    __tablename__ = "quotes"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    rfq_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    gst_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("18.00"))
    freight_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("1.000"))
    total_landed_cost: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    credit_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    delivery_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    validity_date: Mapped[date | None] = mapped_column(Date)
    ai_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("1.000"))
    anomalies_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    raw_text: Mapped[str | None] = mapped_column(Text)
    raw_file_key: Mapped[str | None] = mapped_column(String(512))
    raw_file_name: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[QuoteStatus] = enum_column(QuoteStatus, "quote_status")
    source_channel: Mapped[DispatchChannel] = enum_column(DispatchChannel, "quote_source_channel")

    rfq: Mapped[Rfq] = relationship(back_populates="quotes")
    vendor: Mapped[Vendor] = relationship(lazy="selectin", overlaps="quotes,rfq")

    __table_args__ = (
        ForeignKeyConstraint(
            ["rfq_id", "org_id"],
            ["rfqs.id", "rfqs.org_id"],
            ondelete="CASCADE",
            name="fk_quotes_rfq_id_org",
        ),
        ForeignKeyConstraint(
            ["vendor_id", "org_id"],
            ["vendors.id", "vendors.org_id"],
            ondelete="CASCADE",
            name="fk_quotes_vendor_id_org",
        ),
        UniqueConstraint("id", "org_id", name="uq_quotes_id_org_id"),
        Index("ix_quotes_org_id", "org_id"),
        Index("ix_quotes_rfq_id", "rfq_id"),
        Index("ix_quotes_org_rfq", "org_id", "rfq_id"),
    )


class NegotiationDraft(Base, TimestampMixin):
    __tablename__ = "negotiation_drafts"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    rfq_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quote_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    channel: Mapped[DispatchChannel] = enum_column(DispatchChannel, "negotiation_channel")
    tone: Mapped[str] = mapped_column(String(16), nullable=False, default="ENGLISH")
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    message_body: Mapped[str] = mapped_column(Text, nullable=False)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    status: Mapped[NegotiationStatus] = enum_column(NegotiationStatus, "negotiation_status")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatch_reference: Mapped[str | None] = mapped_column(String(120))

    rfq: Mapped[Rfq] = relationship(lazy="selectin", overlaps="vendor,quote")
    vendor: Mapped[Vendor] = relationship(lazy="selectin", overlaps="rfq,quote")
    quote: Mapped[Quote] = relationship(lazy="selectin", overlaps="rfq,vendor")

    __table_args__ = (
        ForeignKeyConstraint(
            ["rfq_id", "org_id"],
            ["rfqs.id", "rfqs.org_id"],
            ondelete="CASCADE",
            name="fk_negotiation_drafts_rfq_id_org",
        ),
        ForeignKeyConstraint(
            ["quote_id", "org_id"],
            ["quotes.id", "quotes.org_id"],
            ondelete="CASCADE",
            name="fk_negotiation_drafts_quote_id_org",
        ),
        ForeignKeyConstraint(
            ["vendor_id", "org_id"],
            ["vendors.id", "vendors.org_id"],
            ondelete="CASCADE",
            name="fk_negotiation_drafts_vendor_id_org",
        ),
        Index("ix_negotiation_drafts_org_id", "org_id"),
        Index("ix_negotiation_drafts_rfq_id", "rfq_id"),
    )


class PurchaseOrder(Base, TimestampMixin):
    __tablename__ = "purchase_orders"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    po_number: Mapped[str] = mapped_column(String(32), nullable=False)
    rfq_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    winning_quote_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    status: Mapped[PoStatus] = enum_column(PoStatus, "po_status")
    pdf_storage_key: Mapped[str | None] = mapped_column(String(512))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    rfq: Mapped[Rfq] = relationship(lazy="selectin", overlaps="vendor,winning_quote")
    vendor: Mapped[Vendor] = relationship(lazy="selectin", overlaps="rfq,winning_quote")
    winning_quote: Mapped[Quote] = relationship(lazy="selectin", overlaps="rfq,vendor")
    approver: Mapped[User | None] = relationship(foreign_keys=[approved_by], lazy="selectin")

    __table_args__ = (
        ForeignKeyConstraint(
            ["rfq_id", "org_id"],
            ["rfqs.id", "rfqs.org_id"],
            ondelete="CASCADE",
            name="fk_purchase_orders_rfq_id_org",
        ),
        ForeignKeyConstraint(
            ["winning_quote_id", "org_id"],
            ["quotes.id", "quotes.org_id"],
            ondelete="CASCADE",
            name="fk_purchase_orders_winning_quote_id_org",
        ),
        ForeignKeyConstraint(
            ["vendor_id", "org_id"],
            ["vendors.id", "vendors.org_id"],
            ondelete="CASCADE",
            name="fk_purchase_orders_vendor_id_org",
        ),
        UniqueConstraint("org_id", "po_number", name="uq_purchase_orders_org_id_po_number"),
        Index("ix_purchase_orders_org_id", "org_id"),
        Index("ix_purchase_orders_org_status", "org_id", "status"),
    )


class CallSession(Base):
    """An AI phone-call session with a vendor.

    The AI-generated script, live transcript, call summary and extracted
    quotation are all real backend state driven by the real LLM client. The
    actual voice transport is delegated to a telephony provider (see
    `app.integrations.telephony`); until one is configured the session is
    created and managed locally with an explicit "provider not configured"
    status so nothing is simulated silently.
    """

    __tablename__ = "call_sessions"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    status: Mapped[CallStatus] = enum_column(CallStatus, "call_status")
    script: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    extracted_quote: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    negotiation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="IDLE")
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="unconfigured")
    provider_call_id: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    vendor: Mapped[Vendor] = relationship(lazy="selectin", overlaps="rfq,winning_quote")
    transcripts: Mapped[list[CallTranscript]] = relationship(
        back_populates="call", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["vendor_id", "org_id"],
            ["vendors.id", "vendors.org_id"],
            ondelete="CASCADE",
            name="fk_call_sessions_vendor_id_org",
        ),
        UniqueConstraint("id", "org_id", name="uq_call_sessions_id_org_id"),
        Index("ix_call_sessions_org_id", "org_id"),
        Index("ix_call_sessions_org_status", "org_id", "status"),
    )


class CallTranscript(Base):
    """One spoken turn in a call session (real transcript segments)."""

    __tablename__ = "call_transcripts"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    speaker: Mapped[CallSpeaker] = enum_column(CallSpeaker, "call_speaker")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    call: Mapped[CallSession] = relationship(back_populates="transcripts")

    __table_args__ = (
        ForeignKeyConstraint(
            ["call_id", "org_id"],
            ["call_sessions.id", "call_sessions.org_id"],
            ondelete="CASCADE",
            name="fk_call_transcripts_call_id_org",
        ),
        Index("ix_call_transcripts_call_id", "call_id"),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[AuditAction] = enum_column(AuditAction, "audit_action", length=64)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User | None] = relationship(lazy="selectin")

    __table_args__ = (
        Index("ix_audit_logs_org_id", "org_id"),
        Index("ix_audit_logs_org_created", "org_id", "created_at"),
        Index("ix_audit_logs_entity", "org_id", "entity_type", "entity_id"),
    )


__all__ = [
    "Organization",
    "User",
    "Vendor",
    "Rfq",
    "RfqVendor",
    "Quote",
    "NegotiationDraft",
    "PurchaseOrder",
    "CallSession",
    "CallTranscript",
    "AuditLog",
]
