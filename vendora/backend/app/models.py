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
    false,
    func,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.crypto import EncryptedString
from app.db import Base, TimestampMixin
from app.enums import (
    AuditAction,
    DispatchChannel,
    DispatchStatus,
    NegotiationStatus,
    PoStatus,
    QuoteStatus,
    RfqStatus,
    UserRole,
    VoiceBuyerDecision,
    VoiceCallStatus,
    VoiceCampaignStatus,
    VoiceConferenceStatus,
    VoiceConsentStatus,
    VoiceConsentType,
    VoiceJobStatus,
    VoiceJobType,
    VoiceNegotiationEventType,
    VoiceParticipantStatus,
    VoiceParticipantType,
    VoiceQuotationStatus,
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


def enum_column_opt(enum_cls: type, name: str, length: int = 32):
    """Nullable variant of :func:`enum_column`."""
    column = enum_column(enum_cls, name, length)
    column.nullable = True
    return column


def _tenant_fk(table: str, column: str = "org_id", *, nullable: bool = False, ondelete: str = "CASCADE"):
    """Composite foreign key `(column, org_id)` → `(id, org_id)` for tenant safety.

    The constraint name comes from the metadata naming convention
    (`fk_<child_table>_<column>_<parent_table>`), so it is unique per table.
    """
    return ForeignKeyConstraint(
        [column, "org_id"],
        [f"{table}.id", f"{table}.org_id"],
        ondelete=ondelete,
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
    #: Buyer callback number for AI voice procurement (encrypted at rest, masked in API).
    phone: Mapped[str | None] = mapped_column(EncryptedString(255))
    phone_masked: Mapped[str | None] = mapped_column(String(32))
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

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
    #: Voice procurement additions (all additive; existing rows keep working).
    phone: Mapped[str | None] = mapped_column(EncryptedString(255))
    phone_masked: Mapped[str | None] = mapped_column(String(32))
    voice_consent: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    voice_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voice_consent_source: Mapped[str | None] = mapped_column(String(32))
    min_order_quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    #: AVAILABLE | LIMITED | UNAVAILABLE (NULL is treated as AVAILABLE)
    availability_status: Mapped[str | None] = mapped_column(String(24))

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
    #: Voice procurement additions: per-unit target and structured buyer requirements.
    target_unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    requirements_json: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)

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


# --------------------------------------------------------------------------- #
# AI voice procurement
# --------------------------------------------------------------------------- #


class VoiceCampaign(Base, TimestampMixin):
    """One RFQ → one calling campaign. Groups the vendor calls and the buyer call."""

    __tablename__ = "voice_campaigns"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    rfq_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    buyer_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[VoiceCampaignStatus] = enum_column(VoiceCampaignStatus, "voice_campaign_status")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en-IN")
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False, default="Vendora AI")
    buyer_phone: Mapped[str | None] = mapped_column(EncryptedString(255))
    buyer_phone_masked: Mapped[str | None] = mapped_column(String(32))
    buyer_phone_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_vendors: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    #: Vendor discovery snapshot shown to the buyer before any call is placed.
    vendor_selection_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    requirements_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    target_unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    idempotency_key: Mapped[str | None] = mapped_column(String(120))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)

    calls: Mapped[list[VoiceCall]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        _tenant_fk("rfqs", "rfq_id"),
        UniqueConstraint("id", "org_id", name="uq_voice_campaigns_id_org_id"),
        UniqueConstraint("org_id", "idempotency_key", name="uq_voice_campaigns_org_idempotency"),
        Index("ix_voice_campaigns_org_id", "org_id"),
        Index("ix_voice_campaigns_org_status", "org_id", "status"),
        Index("ix_voice_campaigns_rfq_id", "rfq_id"),
        CheckConstraint("max_vendors >= 1 AND max_vendors <= 25", name="voice_campaign_max_vendors"),
    )


class VoiceCall(Base, TimestampMixin):
    """One vendor engagement: vendor leg → hold → buyer leg → three-way conference."""

    __tablename__ = "voice_calls"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    rfq_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    buyer_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[VoiceCallStatus] = enum_column(VoiceCallStatus, "voice_call_status")
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="mock")
    #: True for mock/sandbox calls. Simulated calls never create `quotes` rows.
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    vendor_phone: Mapped[str | None] = mapped_column(EncryptedString(255))
    vendor_phone_masked: Mapped[str | None] = mapped_column(String(32))
    buyer_phone: Mapped[str | None] = mapped_column(EncryptedString(255))
    buyer_phone_masked: Mapped[str | None] = mapped_column(String(32))
    vendor_leg_id: Mapped[str | None] = mapped_column(String(80))
    buyer_leg_id: Mapped[str | None] = mapped_column(String(80))
    ai_leg_id: Mapped[str | None] = mapped_column(String(80))
    vendor_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hold_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hold_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    buyer_called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    buyer_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    conference_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    failure_code: Mapped[str | None] = mapped_column(String(48))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(40))
    negotiation_outcome_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    procurement_summary_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    #: Conversation state: vendor_stage, buyer_stage, asked fields, turn counters.
    conversation_state_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    transcript_summary: Mapped[str | None] = mapped_column(Text)
    buyer_decision: Mapped[VoiceBuyerDecision] = enum_column(
        VoiceBuyerDecision, "voice_buyer_decision", length=24
    )
    buyer_decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    buyer_decision_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    buyer_decision_notes: Mapped[str | None] = mapped_column(Text)
    recording_consent: Mapped[VoiceConsentStatus] = enum_column(VoiceConsentStatus, "voice_recording_consent")
    recording_url: Mapped[str | None] = mapped_column(String(512))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    campaign: Mapped[VoiceCampaign] = relationship(back_populates="calls")
    conference: Mapped[VoiceConference | None] = relationship(
        back_populates="call", uselist=False, lazy="selectin"
    )
    participants: Mapped[list[VoiceParticipant]] = relationship(
        back_populates="call", cascade="all, delete-orphan", lazy="selectin"
    )
    transcripts: Mapped[list[VoiceTranscript]] = relationship(
        back_populates="call",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="VoiceTranscript.sequence",
    )

    __table_args__ = (
        _tenant_fk("voice_campaigns", "campaign_id"),
        _tenant_fk("rfqs", "rfq_id"),
        _tenant_fk("vendors", "vendor_id"),
        UniqueConstraint("id", "org_id", name="uq_voice_calls_id_org_id"),
        # One vendor is never called twice for the same RFQ.
        UniqueConstraint("rfq_id", "vendor_id", name="uq_voice_calls_rfq_vendor"),
        Index("ix_voice_calls_org_id", "org_id"),
        Index("ix_voice_calls_org_status", "org_id", "status"),
        Index("ix_voice_calls_campaign_id", "campaign_id"),
        Index("ix_voice_calls_rfq_id", "rfq_id"),
        Index("ix_voice_calls_vendor_leg_id", "vendor_leg_id"),
        Index("ix_voice_calls_buyer_leg_id", "buyer_leg_id"),
        CheckConstraint("attempt_number >= 1", name="voice_call_attempt_positive"),
    )


class VoiceConference(Base, TimestampMixin):
    """The single bridge that vendor, buyer and AI share."""

    __tablename__ = "voice_conferences"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="mock")
    provider_conference_id: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[VoiceConferenceStatus] = enum_column(VoiceConferenceStatus, "voice_conference_status")
    ai_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ai_muted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    hold_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hold_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    buyer_joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(80))
    failure_reason: Mapped[str | None] = mapped_column(Text)

    call: Mapped[VoiceCall] = relationship(back_populates="conference")
    #: Read-only view of the legs on this bridge; `VoiceCall.participants` owns the rows.
    participants: Mapped[list[VoiceParticipant]] = relationship(
        back_populates="conference", lazy="selectin", overlaps="participants"
    )

    __table_args__ = (
        _tenant_fk("voice_calls", "call_id"),
        UniqueConstraint("id", "org_id", name="uq_voice_conferences_id_org_id"),
        UniqueConstraint("call_id", name="uq_voice_conferences_call_id"),
        Index("ix_voice_conferences_org_id", "org_id"),
        Index("ix_voice_conferences_provider_id", "provider_conference_id"),
    )


class VoiceParticipant(Base, TimestampMixin):
    """A leg on the call: the AI agent, the vendor, or the buyer."""

    __tablename__ = "voice_participants"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    conference_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    participant_type: Mapped[VoiceParticipantType] = enum_column(
        VoiceParticipantType, "voice_participant_type"
    )
    status: Mapped[VoiceParticipantStatus] = enum_column(VoiceParticipantStatus, "voice_participant_status")
    phone: Mapped[str | None] = mapped_column(EncryptedString(255))
    phone_masked: Mapped[str | None] = mapped_column(String(32))
    provider_leg_id: Mapped[str | None] = mapped_column(String(80))
    is_muted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_on_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disconnect_reason: Mapped[str | None] = mapped_column(String(120))

    call: Mapped[VoiceCall] = relationship(back_populates="participants", overlaps="participants")
    conference: Mapped[VoiceConference | None] = relationship(
        back_populates="participants", overlaps="call,participants"
    )

    __table_args__ = (
        _tenant_fk("voice_calls", "call_id"),
        _tenant_fk("voice_conferences", "conference_id", nullable=True),
        UniqueConstraint("id", "org_id", name="uq_voice_participants_id_org_id"),
        Index("ix_voice_participants_org_id", "org_id"),
        Index("ix_voice_participants_call_id", "call_id"),
        Index("ix_voice_participants_leg_id", "provider_leg_id"),
    )


class VendorQuotation(Base, TimestampMixin):
    """Structured quotation captured on a call.

    Every commercial field is nullable. A field the vendor never stated stays ``NULL``
    and is listed in ``not_provided_json`` — it is never defaulted to zero.
    """

    __tablename__ = "vendor_quotations"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    rfq_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    call_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[VoiceQuotationStatus] = enum_column(VoiceQuotationStatus, "voice_quotation_status")
    #: VOICE | SIMULATED | MANUAL
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="VOICE")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    unit: Mapped[str | None] = mapped_column(String(24))

    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    gst_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    freight_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    other_charges: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    other_charges_description: Mapped[str | None] = mapped_column(String(255))
    total_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    taxes_included: Mapped[bool | None] = mapped_column(Boolean)
    delivery_days: Mapped[int | None] = mapped_column(Integer)
    delivery_date: Mapped[date | None] = mapped_column(Date)
    warranty_months: Mapped[int | None] = mapped_column(Integer)
    certification: Mapped[str | None] = mapped_column(String(255))
    payment_terms: Mapped[str | None] = mapped_column(String(255))
    credit_days: Mapped[int | None] = mapped_column(Integer)
    moq: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    negotiable: Mapped[bool | None] = mapped_column(Boolean)
    bulk_discount_available: Mapped[bool | None] = mapped_column(Boolean)
    bulk_discount_details: Mapped[str | None] = mapped_column(Text)
    validity_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)

    #: Field names the vendor never stated (shown as "Not Provided").
    not_provided_json: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    #: Vendor statements that are not yet verified against a document.
    claims_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    #: Fields confirmed by evidence (e.g. a GSTIN match or a written quote).
    verified_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    extraction_confidence: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, default=Decimal("0.000")
    )
    raw_transcript_excerpt: Mapped[str | None] = mapped_column(Text)
    #: Set only when the quotation is complete enough to mirror into `quotes`.
    #: Plain FK (not composite) because a composite ON DELETE SET NULL would try to
    #: null the NOT NULL `org_id`; the application checks the tenant match instead.
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("quotes.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        _tenant_fk("rfqs", "rfq_id"),
        _tenant_fk("vendors", "vendor_id"),
        _tenant_fk("voice_calls", "call_id", nullable=True),
        UniqueConstraint("id", "org_id", name="uq_vendor_quotations_id_org_id"),
        Index("ix_vendor_quotations_org_id", "org_id"),
        Index("ix_vendor_quotations_org_rfq", "org_id", "rfq_id"),
        Index("ix_vendor_quotations_call_id", "call_id"),
        CheckConstraint("unit_price IS NULL OR unit_price >= 0", name="vq_unit_price_non_negative"),
        CheckConstraint("quantity IS NULL OR quantity > 0", name="vq_quantity_positive"),
    )


class VoiceTranscript(Base):
    """One utterance on a call."""

    __tablename__ = "voice_transcripts"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    speaker: Mapped[VoiceParticipantType] = enum_column(VoiceParticipantType, "voice_transcript_speaker")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(String(16))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    #: PROVIDER_STT | VOICE_STT | SIMULATED | SYSTEM
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="PROVIDER_STT")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    call: Mapped[VoiceCall] = relationship(back_populates="transcripts")

    __table_args__ = (
        _tenant_fk("voice_calls", "call_id"),
        Index("ix_voice_transcripts_org_id", "org_id"),
        Index("ix_voice_transcripts_call_seq", "call_id", "sequence"),
    )


class VoiceConsent(Base):
    """Timestamped consent evidence (AI disclosure, recording, conference join, opt-in)."""

    __tablename__ = "voice_consents"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    consent_type: Mapped[VoiceConsentType] = enum_column(VoiceConsentType, "voice_consent_type")
    status: Mapped[VoiceConsentStatus] = enum_column(VoiceConsentStatus, "voice_consent_status")
    evidence_text: Mapped[str | None] = mapped_column(Text)
    #: VOICE | DASHBOARD | IMPORT | VENDOR_PORTAL
    evidence_source: Mapped[str] = mapped_column(String(24), nullable=False, default="VOICE")
    ip_address: Mapped[str | None] = mapped_column(String(64))
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        _tenant_fk("voice_calls", "call_id", nullable=True),
        _tenant_fk("voice_campaigns", "campaign_id", nullable=True),
        _tenant_fk("vendors", "vendor_id", nullable=True),
        Index("ix_voice_consents_org_id", "org_id"),
        Index("ix_voice_consents_call_id", "call_id"),
        Index("ix_voice_consents_org_type", "org_id", "consent_type"),
    )


class VoiceNegotiationEvent(Base):
    """A price or term that changed, was proposed, or was agreed during the call."""

    __tablename__ = "voice_negotiation_events"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    event_type: Mapped[VoiceNegotiationEventType] = enum_column(
        VoiceNegotiationEventType, "voice_negotiation_event_type"
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_value: Mapped[str | None] = mapped_column(String(255))
    new_value: Mapped[str | None] = mapped_column(String(255))
    proposed_by: Mapped[VoiceParticipantType] = enum_column(
        VoiceParticipantType, "voice_negotiation_proposed_by"
    )
    accepted: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        _tenant_fk("voice_calls", "call_id"),
        _tenant_fk("vendor_quotations", "quotation_id", nullable=True),
        Index("ix_voice_negotiation_events_org_id", "org_id"),
        Index("ix_voice_negotiation_events_call_id", "call_id"),
    )


class VoiceWebhookEvent(Base):
    """Provider webhook idempotency ledger (one row per provider event id)."""

    __tablename__ = "voice_webhook_events"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    event_type: Mapped[str | None] = mapped_column(String(80))
    call_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    #: RECEIVED | PROCESSED | IGNORED | FAILED
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="RECEIVED")
    error: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("provider", "provider_event_id", name="uq_voice_webhook_provider_event"),
        Index("ix_voice_webhook_events_call_id", "call_id"),
        Index("ix_voice_webhook_events_created", "created_at"),
    )


class VoiceJob(Base, TimestampMixin):
    """Durable background job: dial vendor, dial buyer, hold timeout, retries, polling."""

    __tablename__ = "voice_jobs"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    job_type: Mapped[VoiceJobType] = enum_column(VoiceJobType, "voice_job_type")
    status: Mapped[VoiceJobStatus] = enum_column(VoiceJobStatus, "voice_job_status")
    call_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    last_error: Mapped[str | None] = mapped_column(Text)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        Index("ix_voice_jobs_status_run_at", "status", "run_at"),
        Index("ix_voice_jobs_org_id", "org_id"),
        Index("ix_voice_jobs_call_id", "call_id"),
    )


class VoicePhoneVerification(Base):
    """One-time code that proves the buyer controls the callback number."""

    __tablename__ = "voice_phone_verifications"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    phone: Mapped[str | None] = mapped_column(EncryptedString(255))
    phone_masked: Mapped[str | None] = mapped_column(String(32))
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_voice_phone_verifications_org_id", "org_id"),
        Index("ix_voice_phone_verifications_user_id", "user_id"),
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
    "AuditLog",
    "VendorQuotation",
    "VoiceCall",
    "VoiceCampaign",
    "VoiceConference",
    "VoiceConsent",
    "VoiceJob",
    "VoiceNegotiationEvent",
    "VoiceParticipant",
    "VoicePhoneVerification",
    "VoiceTranscript",
    "VoiceWebhookEvent",
]
