"""AI voice procurement: campaigns, calls, conferences, participants, quotations,
transcripts, consents, negotiation events, webhook ledger, jobs and phone verification.

Additive only: existing tables keep every row; `users`, `vendors` and `rfqs` gain
nullable/defaulted columns for voice calling.

Revision ID: 0004_voice_procurement
Revises: 0003_tenant_fk
Create Date: 2026-12-03
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

import app.crypto

revision: str = '0004_voice_procurement'
down_revision: Union[str, None] = '0003_tenant_fk'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the voice procurement tables and extend users/vendors/rfqs."""
    op.create_table('voice_jobs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('job_type', sa.Enum('START_VENDOR_CALL', 'PLACE_BUYER_CALL', 'HOLD_TIMEOUT', 'FINALIZE_CALL', 'RETRY_CALL', 'POLL_PROVIDER', 'TRANSCRIBE_RECORDING', 'SIMULATE_CALL', name='voice_job_type', native_enum=False, length=32), nullable=False),
    sa.Column('status', sa.Enum('PENDING', 'RUNNING', 'DONE', 'FAILED', 'CANCELLED', name='voice_job_status', native_enum=False, length=32), nullable=False),
    sa.Column('call_id', sa.Uuid(), nullable=True),
    sa.Column('campaign_id', sa.Uuid(), nullable=True),
    sa.Column('payload_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('run_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('locked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('locked_by', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_jobs_org_id_organizations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_jobs'))
    )
    with op.batch_alter_table('voice_jobs', schema=None) as batch_op:
        batch_op.create_index('ix_voice_jobs_call_id', ['call_id'], unique=False)
        batch_op.create_index('ix_voice_jobs_org_id', ['org_id'], unique=False)
        batch_op.create_index('ix_voice_jobs_status_run_at', ['status', 'run_at'], unique=False)

    op.create_table('voice_webhook_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=True),
    sa.Column('provider', sa.String(length=24), nullable=False),
    sa.Column('provider_event_id', sa.String(length=160), nullable=False),
    sa.Column('event_type', sa.String(length=80), nullable=True),
    sa.Column('call_id', sa.Uuid(), nullable=True),
    sa.Column('signature_valid', sa.Boolean(), nullable=False),
    sa.Column('payload_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_webhook_events_org_id_organizations'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_webhook_events')),
    sa.UniqueConstraint('provider', 'provider_event_id', name='uq_voice_webhook_provider_event')
    )
    with op.batch_alter_table('voice_webhook_events', schema=None) as batch_op:
        batch_op.create_index('ix_voice_webhook_events_call_id', ['call_id'], unique=False)
        batch_op.create_index('ix_voice_webhook_events_created', ['created_at'], unique=False)

    op.create_table('voice_phone_verifications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('phone', app.crypto.EncryptedString(length=255), nullable=True),
    sa.Column('phone_masked', sa.String(length=32), nullable=True),
    sa.Column('code_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_phone_verifications_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_voice_phone_verifications_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_phone_verifications'))
    )
    with op.batch_alter_table('voice_phone_verifications', schema=None) as batch_op:
        batch_op.create_index('ix_voice_phone_verifications_org_id', ['org_id'], unique=False)
        batch_op.create_index('ix_voice_phone_verifications_user_id', ['user_id'], unique=False)

    op.create_table('voice_campaigns',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('rfq_id', sa.Uuid(), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('buyer_user_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.Enum('DRAFT', 'READY', 'RUNNING', 'PAUSED', 'COMPLETED', 'CANCELLED', 'FAILED', name='voice_campaign_status', native_enum=False, length=32), nullable=False),
    sa.Column('language', sa.String(length=16), nullable=False),
    sa.Column('agent_name', sa.String(length=80), nullable=False),
    sa.Column('buyer_phone', app.crypto.EncryptedString(length=255), nullable=True),
    sa.Column('buyer_phone_masked', sa.String(length=32), nullable=True),
    sa.Column('buyer_phone_verified', sa.Boolean(), nullable=False),
    sa.Column('max_vendors', sa.Integer(), nullable=False),
    sa.Column('vendor_selection_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('requirements_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('target_unit_price', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('idempotency_key', sa.String(length=120), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('paused_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.Column('summary_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint('max_vendors >= 1 AND max_vendors <= 25', name=op.f('ck_voice_campaigns_voice_campaign_max_vendors')),
    sa.ForeignKeyConstraint(['buyer_user_id'], ['users.id'], name=op.f('fk_voice_campaigns_buyer_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_voice_campaigns_created_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_campaigns_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['rfq_id', 'org_id'], ['rfqs.id', 'rfqs.org_id'], name=op.f('fk_voice_campaigns_rfq_id_rfqs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_campaigns')),
    sa.UniqueConstraint('id', 'org_id', name='uq_voice_campaigns_id_org_id'),
    sa.UniqueConstraint('org_id', 'idempotency_key', name='uq_voice_campaigns_org_idempotency')
    )
    with op.batch_alter_table('voice_campaigns', schema=None) as batch_op:
        batch_op.create_index('ix_voice_campaigns_org_id', ['org_id'], unique=False)
        batch_op.create_index('ix_voice_campaigns_org_status', ['org_id', 'status'], unique=False)
        batch_op.create_index('ix_voice_campaigns_rfq_id', ['rfq_id'], unique=False)

    op.create_table('voice_calls',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('campaign_id', sa.Uuid(), nullable=False),
    sa.Column('rfq_id', sa.Uuid(), nullable=False),
    sa.Column('vendor_id', sa.Uuid(), nullable=False),
    sa.Column('buyer_user_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.Enum('PENDING', 'INITIATING', 'RINGING_VENDOR', 'VENDOR_CONNECTED', 'AI_NEGOTIATING', 'WAITING_FOR_BUYER', 'CALLING_BUYER', 'BUYER_CONNECTED', 'CONFERENCE_ACTIVE', 'COMPLETED', 'FAILED', 'CANCELLED', 'CALLBACK_REQUIRED', name='voice_call_status', native_enum=False, length=32), nullable=False),
    sa.Column('provider', sa.String(length=24), nullable=False),
    sa.Column('is_simulated', sa.Boolean(), nullable=False),
    sa.Column('attempt_number', sa.Integer(), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('vendor_phone', app.crypto.EncryptedString(length=255), nullable=True),
    sa.Column('vendor_phone_masked', sa.String(length=32), nullable=True),
    sa.Column('buyer_phone', app.crypto.EncryptedString(length=255), nullable=True),
    sa.Column('buyer_phone_masked', sa.String(length=32), nullable=True),
    sa.Column('vendor_leg_id', sa.String(length=80), nullable=True),
    sa.Column('buyer_leg_id', sa.String(length=80), nullable=True),
    sa.Column('ai_leg_id', sa.String(length=80), nullable=True),
    sa.Column('vendor_connected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('hold_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('hold_deadline_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('buyer_called_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('buyer_connected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('conference_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('duration_seconds', sa.Integer(), nullable=True),
    sa.Column('failure_code', sa.String(length=48), nullable=True),
    sa.Column('failure_reason', sa.Text(), nullable=True),
    sa.Column('outcome', sa.String(length=40), nullable=True),
    sa.Column('negotiation_outcome_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('procurement_summary_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('conversation_state_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('transcript_summary', sa.Text(), nullable=True),
    sa.Column('buyer_decision', sa.Enum('PENDING', 'APPROVED', 'DECLINED', 'CALL_LATER', 'REJECTED', name='voice_buyer_decision', native_enum=False, length=24), nullable=False),
    sa.Column('buyer_decision_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('buyer_decision_by', sa.Uuid(), nullable=True),
    sa.Column('buyer_decision_notes', sa.Text(), nullable=True),
    sa.Column('recording_consent', sa.Enum('PENDING', 'GRANTED', 'DECLINED', 'NOT_OBTAINED', 'NOT_APPLICABLE', name='voice_recording_consent', native_enum=False, length=32), nullable=False),
    sa.Column('recording_url', sa.String(length=512), nullable=True),
    sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint('attempt_number >= 1', name=op.f('ck_voice_calls_voice_call_attempt_positive')),
    sa.ForeignKeyConstraint(['buyer_decision_by'], ['users.id'], name=op.f('fk_voice_calls_buyer_decision_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['buyer_user_id'], ['users.id'], name=op.f('fk_voice_calls_buyer_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['campaign_id', 'org_id'], ['voice_campaigns.id', 'voice_campaigns.org_id'], name=op.f('fk_voice_calls_campaign_id_voice_campaigns'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_calls_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['rfq_id', 'org_id'], ['rfqs.id', 'rfqs.org_id'], name=op.f('fk_voice_calls_rfq_id_rfqs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['vendor_id', 'org_id'], ['vendors.id', 'vendors.org_id'], name=op.f('fk_voice_calls_vendor_id_vendors'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_calls')),
    sa.UniqueConstraint('id', 'org_id', name='uq_voice_calls_id_org_id'),
    sa.UniqueConstraint('rfq_id', 'vendor_id', name='uq_voice_calls_rfq_vendor')
    )
    with op.batch_alter_table('voice_calls', schema=None) as batch_op:
        batch_op.create_index('ix_voice_calls_buyer_leg_id', ['buyer_leg_id'], unique=False)
        batch_op.create_index('ix_voice_calls_campaign_id', ['campaign_id'], unique=False)
        batch_op.create_index('ix_voice_calls_org_id', ['org_id'], unique=False)
        batch_op.create_index('ix_voice_calls_org_status', ['org_id', 'status'], unique=False)
        batch_op.create_index('ix_voice_calls_rfq_id', ['rfq_id'], unique=False)
        batch_op.create_index('ix_voice_calls_vendor_leg_id', ['vendor_leg_id'], unique=False)

    op.create_table('vendor_quotations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('rfq_id', sa.Uuid(), nullable=False),
    sa.Column('vendor_id', sa.Uuid(), nullable=False),
    sa.Column('call_id', sa.Uuid(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('is_latest', sa.Boolean(), nullable=False),
    sa.Column('status', sa.Enum('DRAFT', 'VENDOR_CLAIMED', 'NEGOTIATED', 'VERIFIED', 'REJECTED', 'SUPERSEDED', name='voice_quotation_status', native_enum=False, length=32), nullable=False),
    sa.Column('source', sa.String(length=24), nullable=False),
    sa.Column('currency', sa.String(length=8), nullable=False),
    sa.Column('unit', sa.String(length=24), nullable=True),
    sa.Column('unit_price', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('quantity', sa.Numeric(precision=14, scale=3), nullable=True),
    sa.Column('gst_percent', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('freight_cost', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('other_charges', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('other_charges_description', sa.String(length=255), nullable=True),
    sa.Column('total_price', sa.Numeric(precision=16, scale=2), nullable=True),
    sa.Column('taxes_included', sa.Boolean(), nullable=True),
    sa.Column('delivery_days', sa.Integer(), nullable=True),
    sa.Column('delivery_date', sa.Date(), nullable=True),
    sa.Column('warranty_months', sa.Integer(), nullable=True),
    sa.Column('certification', sa.String(length=255), nullable=True),
    sa.Column('payment_terms', sa.String(length=255), nullable=True),
    sa.Column('credit_days', sa.Integer(), nullable=True),
    sa.Column('moq', sa.Numeric(precision=14, scale=3), nullable=True),
    sa.Column('negotiable', sa.Boolean(), nullable=True),
    sa.Column('bulk_discount_available', sa.Boolean(), nullable=True),
    sa.Column('bulk_discount_details', sa.Text(), nullable=True),
    sa.Column('validity_date', sa.Date(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('not_provided_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('claims_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('verified_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('extraction_confidence', sa.Numeric(precision=4, scale=3), nullable=False),
    sa.Column('raw_transcript_excerpt', sa.Text(), nullable=True),
    sa.Column('quote_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint('quantity IS NULL OR quantity > 0', name=op.f('ck_vendor_quotations_vq_quantity_positive')),
    sa.CheckConstraint('unit_price IS NULL OR unit_price >= 0', name=op.f('ck_vendor_quotations_vq_unit_price_non_negative')),
    sa.ForeignKeyConstraint(['call_id', 'org_id'], ['voice_calls.id', 'voice_calls.org_id'], name=op.f('fk_vendor_quotations_call_id_voice_calls'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_vendor_quotations_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['quote_id'], ['quotes.id'], name=op.f('fk_vendor_quotations_quote_id_quotes'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['rfq_id', 'org_id'], ['rfqs.id', 'rfqs.org_id'], name=op.f('fk_vendor_quotations_rfq_id_rfqs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['vendor_id', 'org_id'], ['vendors.id', 'vendors.org_id'], name=op.f('fk_vendor_quotations_vendor_id_vendors'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_vendor_quotations')),
    sa.UniqueConstraint('id', 'org_id', name='uq_vendor_quotations_id_org_id')
    )
    with op.batch_alter_table('vendor_quotations', schema=None) as batch_op:
        batch_op.create_index('ix_vendor_quotations_call_id', ['call_id'], unique=False)
        batch_op.create_index('ix_vendor_quotations_org_id', ['org_id'], unique=False)
        batch_op.create_index('ix_vendor_quotations_org_rfq', ['org_id', 'rfq_id'], unique=False)

    op.create_table('voice_conferences',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('call_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=24), nullable=False),
    sa.Column('provider_conference_id', sa.String(length=120), nullable=True),
    sa.Column('status', sa.Enum('CREATED', 'VENDOR_ON_HOLD', 'CALLING_BUYER', 'BUYER_JOINED', 'ACTIVE', 'COMPLETED', 'FAILED', 'CANCELLED', name='voice_conference_status', native_enum=False, length=32), nullable=False),
    sa.Column('ai_enabled', sa.Boolean(), nullable=False),
    sa.Column('ai_muted', sa.Boolean(), nullable=False),
    sa.Column('hold_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('hold_deadline_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('buyer_joined_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('end_reason', sa.String(length=80), nullable=True),
    sa.Column('failure_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['call_id', 'org_id'], ['voice_calls.id', 'voice_calls.org_id'], name=op.f('fk_voice_conferences_call_id_voice_calls'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_conferences_org_id_organizations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_conferences')),
    sa.UniqueConstraint('call_id', name='uq_voice_conferences_call_id'),
    sa.UniqueConstraint('id', 'org_id', name='uq_voice_conferences_id_org_id')
    )
    with op.batch_alter_table('voice_conferences', schema=None) as batch_op:
        batch_op.create_index('ix_voice_conferences_org_id', ['org_id'], unique=False)
        batch_op.create_index('ix_voice_conferences_provider_id', ['provider_conference_id'], unique=False)

    op.create_table('voice_consents',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('call_id', sa.Uuid(), nullable=True),
    sa.Column('campaign_id', sa.Uuid(), nullable=True),
    sa.Column('vendor_id', sa.Uuid(), nullable=True),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('consent_type', sa.Enum('AI_DISCLOSURE', 'RECORDING', 'CONFERENCE_JOIN', 'DATA_PROCESSING', 'VENDOR_OPT_IN', 'BUYER_OPT_IN', name='voice_consent_type', native_enum=False, length=32), nullable=False),
    sa.Column('status', sa.Enum('PENDING', 'GRANTED', 'DECLINED', 'NOT_OBTAINED', 'NOT_APPLICABLE', name='voice_consent_status', native_enum=False, length=32), nullable=False),
    sa.Column('evidence_text', sa.Text(), nullable=True),
    sa.Column('evidence_source', sa.String(length=24), nullable=False),
    sa.Column('ip_address', sa.String(length=64), nullable=True),
    sa.Column('granted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['call_id', 'org_id'], ['voice_calls.id', 'voice_calls.org_id'], name=op.f('fk_voice_consents_call_id_voice_calls'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['campaign_id', 'org_id'], ['voice_campaigns.id', 'voice_campaigns.org_id'], name=op.f('fk_voice_consents_campaign_id_voice_campaigns'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_consents_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_voice_consents_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['vendor_id', 'org_id'], ['vendors.id', 'vendors.org_id'], name=op.f('fk_voice_consents_vendor_id_vendors'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_consents'))
    )
    with op.batch_alter_table('voice_consents', schema=None) as batch_op:
        batch_op.create_index('ix_voice_consents_call_id', ['call_id'], unique=False)
        batch_op.create_index('ix_voice_consents_org_id', ['org_id'], unique=False)
        batch_op.create_index('ix_voice_consents_org_type', ['org_id', 'consent_type'], unique=False)

    op.create_table('voice_transcripts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('call_id', sa.Uuid(), nullable=False),
    sa.Column('speaker', sa.Enum('AI_AGENT', 'VENDOR', 'BUYER', 'SYSTEM', name='voice_transcript_speaker', native_enum=False, length=32), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('language', sa.String(length=16), nullable=True),
    sa.Column('confidence', sa.Numeric(precision=4, scale=3), nullable=True),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('source', sa.String(length=24), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['call_id', 'org_id'], ['voice_calls.id', 'voice_calls.org_id'], name=op.f('fk_voice_transcripts_call_id_voice_calls'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_transcripts_org_id_organizations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_transcripts'))
    )
    with op.batch_alter_table('voice_transcripts', schema=None) as batch_op:
        batch_op.create_index('ix_voice_transcripts_call_seq', ['call_id', 'sequence'], unique=False)
        batch_op.create_index('ix_voice_transcripts_org_id', ['org_id'], unique=False)

    op.create_table('voice_negotiation_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('call_id', sa.Uuid(), nullable=False),
    sa.Column('quotation_id', sa.Uuid(), nullable=True),
    sa.Column('event_type', sa.Enum('PRICE_PROPOSED', 'PRICE_AGREED', 'QUANTITY_CHANGED', 'DELIVERY_CHANGED', 'PAYMENT_CHANGED', 'WARRANTY_CHANGED', 'OTHER_TERM_CHANGED', name='voice_negotiation_event_type', native_enum=False, length=32), nullable=False),
    sa.Column('field_name', sa.String(length=64), nullable=False),
    sa.Column('previous_value', sa.String(length=255), nullable=True),
    sa.Column('new_value', sa.String(length=255), nullable=True),
    sa.Column('proposed_by', sa.Enum('AI_AGENT', 'VENDOR', 'BUYER', 'SYSTEM', name='voice_negotiation_proposed_by', native_enum=False, length=32), nullable=False),
    sa.Column('accepted', sa.Boolean(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['call_id', 'org_id'], ['voice_calls.id', 'voice_calls.org_id'], name=op.f('fk_voice_negotiation_events_call_id_voice_calls'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_negotiation_events_org_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['quotation_id', 'org_id'], ['vendor_quotations.id', 'vendor_quotations.org_id'], name=op.f('fk_voice_negotiation_events_quotation_id_vendor_quotations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_negotiation_events'))
    )
    with op.batch_alter_table('voice_negotiation_events', schema=None) as batch_op:
        batch_op.create_index('ix_voice_negotiation_events_call_id', ['call_id'], unique=False)
        batch_op.create_index('ix_voice_negotiation_events_org_id', ['org_id'], unique=False)

    op.create_table('voice_participants',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('call_id', sa.Uuid(), nullable=False),
    sa.Column('conference_id', sa.Uuid(), nullable=True),
    sa.Column('participant_type', sa.Enum('AI_AGENT', 'VENDOR', 'BUYER', 'SYSTEM', name='voice_participant_type', native_enum=False, length=32), nullable=False),
    sa.Column('status', sa.Enum('PENDING', 'DIALING', 'RINGING', 'CONNECTED', 'ON_HOLD', 'DISCONNECTED', 'FAILED', name='voice_participant_status', native_enum=False, length=32), nullable=False),
    sa.Column('phone', app.crypto.EncryptedString(length=255), nullable=True),
    sa.Column('phone_masked', sa.String(length=32), nullable=True),
    sa.Column('provider_leg_id', sa.String(length=80), nullable=True),
    sa.Column('is_muted', sa.Boolean(), nullable=False),
    sa.Column('is_on_hold', sa.Boolean(), nullable=False),
    sa.Column('connected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('disconnected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('disconnect_reason', sa.String(length=120), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['call_id', 'org_id'], ['voice_calls.id', 'voice_calls.org_id'], name=op.f('fk_voice_participants_call_id_voice_calls'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['conference_id', 'org_id'], ['voice_conferences.id', 'voice_conferences.org_id'], name=op.f('fk_voice_participants_conference_id_voice_conferences'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], name=op.f('fk_voice_participants_org_id_organizations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voice_participants')),
    sa.UniqueConstraint('id', 'org_id', name='uq_voice_participants_id_org_id')
    )
    with op.batch_alter_table('voice_participants', schema=None) as batch_op:
        batch_op.create_index('ix_voice_participants_call_id', ['call_id'], unique=False)
        batch_op.create_index('ix_voice_participants_leg_id', ['provider_leg_id'], unique=False)
        batch_op.create_index('ix_voice_participants_org_id', ['org_id'], unique=False)

    with op.batch_alter_table('rfqs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('target_unit_price', sa.Numeric(precision=14, scale=2), nullable=True))
        batch_op.add_column(sa.Column('requirements_json', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('phone', app.crypto.EncryptedString(length=255), nullable=True))
        batch_op.add_column(sa.Column('phone_masked', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('phone_verified_at', sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table('vendors', schema=None) as batch_op:
        batch_op.add_column(sa.Column('phone', app.crypto.EncryptedString(length=255), nullable=True))
        batch_op.add_column(sa.Column('phone_masked', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('voice_consent', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('voice_consent_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('voice_consent_source', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('min_order_quantity', sa.Numeric(precision=14, scale=3), nullable=True))
        batch_op.add_column(sa.Column('availability_status', sa.String(length=24), nullable=True))



def downgrade() -> None:
    """Drop the voice procurement tables and the columns added to existing tables."""
    with op.batch_alter_table('vendors', schema=None) as batch_op:
        batch_op.drop_column('availability_status')
        batch_op.drop_column('min_order_quantity')
        batch_op.drop_column('voice_consent_source')
        batch_op.drop_column('voice_consent_at')
        batch_op.drop_column('voice_consent')
        batch_op.drop_column('phone_masked')
        batch_op.drop_column('phone')

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('phone_verified_at')
        batch_op.drop_column('phone_masked')
        batch_op.drop_column('phone')

    with op.batch_alter_table('rfqs', schema=None) as batch_op:
        batch_op.drop_column('requirements_json')
        batch_op.drop_column('target_unit_price')

    with op.batch_alter_table('voice_participants', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_participants_org_id')
        batch_op.drop_index('ix_voice_participants_leg_id')
        batch_op.drop_index('ix_voice_participants_call_id')

    op.drop_table('voice_participants')
    with op.batch_alter_table('voice_negotiation_events', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_negotiation_events_org_id')
        batch_op.drop_index('ix_voice_negotiation_events_call_id')

    op.drop_table('voice_negotiation_events')
    with op.batch_alter_table('voice_transcripts', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_transcripts_org_id')
        batch_op.drop_index('ix_voice_transcripts_call_seq')

    op.drop_table('voice_transcripts')
    with op.batch_alter_table('voice_consents', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_consents_org_type')
        batch_op.drop_index('ix_voice_consents_org_id')
        batch_op.drop_index('ix_voice_consents_call_id')

    op.drop_table('voice_consents')
    with op.batch_alter_table('voice_conferences', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_conferences_provider_id')
        batch_op.drop_index('ix_voice_conferences_org_id')

    op.drop_table('voice_conferences')
    with op.batch_alter_table('vendor_quotations', schema=None) as batch_op:
        batch_op.drop_index('ix_vendor_quotations_org_rfq')
        batch_op.drop_index('ix_vendor_quotations_org_id')
        batch_op.drop_index('ix_vendor_quotations_call_id')

    op.drop_table('vendor_quotations')
    with op.batch_alter_table('voice_calls', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_calls_vendor_leg_id')
        batch_op.drop_index('ix_voice_calls_rfq_id')
        batch_op.drop_index('ix_voice_calls_org_status')
        batch_op.drop_index('ix_voice_calls_org_id')
        batch_op.drop_index('ix_voice_calls_campaign_id')
        batch_op.drop_index('ix_voice_calls_buyer_leg_id')

    op.drop_table('voice_calls')
    with op.batch_alter_table('voice_campaigns', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_campaigns_rfq_id')
        batch_op.drop_index('ix_voice_campaigns_org_status')
        batch_op.drop_index('ix_voice_campaigns_org_id')

    op.drop_table('voice_campaigns')
    with op.batch_alter_table('voice_phone_verifications', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_phone_verifications_user_id')
        batch_op.drop_index('ix_voice_phone_verifications_org_id')

    op.drop_table('voice_phone_verifications')
    with op.batch_alter_table('voice_webhook_events', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_webhook_events_created')
        batch_op.drop_index('ix_voice_webhook_events_call_id')

    op.drop_table('voice_webhook_events')
    with op.batch_alter_table('voice_jobs', schema=None) as batch_op:
        batch_op.drop_index('ix_voice_jobs_status_run_at')
        batch_op.drop_index('ix_voice_jobs_org_id')
        batch_op.drop_index('ix_voice_jobs_call_id')

    op.drop_table('voice_jobs')
