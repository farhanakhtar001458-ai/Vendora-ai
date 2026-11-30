"""add quoted quantity to quotes

Revision ID: 0002_quote_quantity
Revises: 0001_initial
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0002_quote_quantity"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("quotes", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("quantity", sa.Numeric(14, 3), nullable=False, server_default="1.000"),
        )
    # Backfill from the owning RFQ so landed-cost maths stay coherent (ANSI SQL).
    op.execute(
        """
        UPDATE quotes
        SET quantity = (
            SELECT rfqs.quantity
            FROM rfqs
            WHERE rfqs.id = quotes.rfq_id
        )
        WHERE EXISTS (
            SELECT 1
            FROM rfqs
            WHERE rfqs.id = quotes.rfq_id
        )
        """
    )
    with op.batch_alter_table("quotes", schema=None) as batch_op:
        batch_op.alter_column("quantity", existing_type=sa.Numeric(14, 3), server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("quotes", schema=None) as batch_op:
        batch_op.drop_column("quantity")
