"""tenant integrity: named composite FKs that stay cascadable

Composite `(child_id, org_id)` foreign keys make cross-tenant linkage impossible
at the database level. `org_id` is deliberately nullable *within* the composite
constraint so deleting a tenant (or a rebuildable child such as quotes) cascades
without tripping MATCH SIMPLE orphan checks. The ORM keeps `org_id` NOT NULL on
insert, and every query additionally filters on it.

Revision ID: 0003_tenant_fk
Revises: 0002_quote_quantity
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0003_tenant_fk"
down_revision: str | None = "0002_quote_quantity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# table -> (child column, referenced table, referenced column)
_TARGETS: dict[str, list[tuple[str, str]]] = {
    "rfq_vendors": [("rfq_id", "rfqs"), ("vendor_id", "vendors")],
    "quotes": [("rfq_id", "rfqs"), ("vendor_id", "vendors")],
    "negotiation_drafts": [("rfq_id", "rfqs"), ("quote_id", "quotes"), ("vendor_id", "vendors")],
    "purchase_orders": [("rfq_id", "rfqs"), ("winning_quote_id", "quotes"), ("vendor_id", "vendors")],
}


def _drop_matching_fks(table: str) -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT con.conname, pg_get_constraintdef(con.oid) AS definition
            FROM pg_constraint con
            JOIN pg_class rel ON rel.oid = con.conrelid
            WHERE rel.relname = :table AND con.contype = 'f'
            """
        ),
        {"table": table},
    ).fetchall()
    for name, definition in rows:
        if (
            "(rfq_id, org_id)" in definition
            or "(vendor_id, org_id)" in definition
            or "(quote_id, org_id)" in definition
            or "(winning_quote_id, org_id)" in definition
        ):
            op.drop_constraint(name, table, type_="foreignkey")


def upgrade() -> None:
    for table, targets in _TARGETS.items():
        _drop_matching_fks(table)
        op.alter_column(table, "org_id", existing_type=sa.Uuid(), nullable=True)
        for column, parent in targets:
            op.create_foreign_key(
                f"fk_{table}_{column}_org",
                table,
                parent,
                [column, "org_id"],
                ["id", "org_id"],
                ondelete="CASCADE",
            )


def downgrade() -> None:
    for table, targets in _TARGETS.items():
        for column, _parent in targets:
            op.drop_constraint(f"fk_{table}_{column}_org", table, type_="foreignkey")
        op.alter_column(table, "org_id", existing_type=sa.Uuid(), nullable=False)
