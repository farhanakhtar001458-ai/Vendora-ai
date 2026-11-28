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
    op.add_column(
        "quotes",
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False, server_default="1.000"),
    )
    # Backfill from the owning RFQ so landed-cost maths stay coherent.
    op.execute(
        """
        UPDATE quotes AS q
        SET quantity = r.quantity
        FROM rfqs AS r
        WHERE q.rfq_id = r.id
        """
    )
    op.alter_column("quotes", "quantity", server_default=None)


def downgrade() -> None:
    op.drop_column("quotes", "quantity")
