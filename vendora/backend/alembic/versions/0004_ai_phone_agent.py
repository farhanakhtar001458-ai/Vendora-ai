"""AI phone agent: call sessions + transcripts

Adds the `call_sessions` and `call_transcripts` tables backing the AI phone
agent. Call sessions carry the AI-generated script, summary, extracted
quotation and negotiation status; transcripts hold the real spoken segments.

Revision ID: 0004_ai_phone_agent
Revises: 0003_tenant_fk
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_ai_phone_agent"
down_revision: str | None = "0003_tenant_fk"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "call_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("script", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("extracted_quote", sa.JSON(), nullable=False),
        sa.Column("negotiation_status", sa.String(32), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("provider_call_id", sa.String(120), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["vendor_id", "org_id"],
            ["vendors.id", "vendors.org_id"],
            ondelete="CASCADE",
            name="fk_call_sessions_vendor_id_org",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL", name="fk_call_sessions_created_by"
        ),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], ondelete="CASCADE", name="fk_call_sessions_org_id"
        ),
        sa.UniqueConstraint("id", "org_id", name="uq_call_sessions_id_org_id"),
        sa.Index("ix_call_sessions_org_id", "org_id"),
        sa.Index("ix_call_sessions_org_status", "org_id", "status"),
    )

    op.create_table(
        "call_transcripts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("call_id", sa.Uuid(), nullable=False),
        sa.Column("speaker", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["call_id", "org_id"],
            ["call_sessions.id", "call_sessions.org_id"],
            ondelete="CASCADE",
            name="fk_call_transcripts_call_id_org",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], ondelete="CASCADE", name="fk_call_transcripts_org_id"
        ),
        sa.Index("ix_call_transcripts_call_id", "call_id"),
    )


def downgrade() -> None:
    op.drop_table("call_transcripts")
    op.drop_table("call_sessions")
