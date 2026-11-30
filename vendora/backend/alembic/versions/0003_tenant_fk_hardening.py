"""tenant integrity: named composite FKs that stay cascadable

Composite `(child_id, org_id)` foreign keys make cross-tenant linkage impossible
at the database level while keeping `org_id` NOT NULL to match the ORM models.

Revision ID: 0003_tenant_fk
Revises: 0002_quote_quantity
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_tenant_fk"
down_revision: str | None = "0002_quote_quantity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# table -> list of (child column, referenced table)
_TARGETS: dict[str, list[tuple[str, str]]] = {
    "rfq_vendors": [("rfq_id", "rfqs"), ("vendor_id", "vendors")],
    "quotes": [("rfq_id", "rfqs"), ("vendor_id", "vendors")],
    "negotiation_drafts": [("rfq_id", "rfqs"), ("quote_id", "quotes"), ("vendor_id", "vendors")],
    "purchase_orders": [("rfq_id", "rfqs"), ("winning_quote_id", "quotes"), ("vendor_id", "vendors")],
}


def _matching_fk_names(connection: sa.Connection, table: str) -> list[str]:
    inspector = sa.inspect(connection)
    names: list[str] = []
    for fk in inspector.get_foreign_keys(table):
        cols = tuple(fk.get("constrained_columns") or ())
        if fk.get("name") and len(cols) == 2 and cols[1] == "org_id":
            names.append(fk["name"])
    return names


def upgrade() -> None:
    connection = op.get_bind()
    for table, targets in _TARGETS.items():
        existing_fks = _matching_fk_names(connection, table)
        with op.batch_alter_table(table, schema=None) as batch_op:
            for fk_name in existing_fks:
                batch_op.drop_constraint(fk_name, type_="foreignkey")
            batch_op.alter_column("org_id", existing_type=sa.Uuid(), nullable=False)
            for column, parent in targets:
                batch_op.create_foreign_key(
                    f"fk_{table}_{column}_org",
                    parent,
                    [column, "org_id"],
                    ["id", "org_id"],
                    ondelete="CASCADE",
                )


def downgrade() -> None:
    for table, targets in _TARGETS.items():
        with op.batch_alter_table(table, schema=None) as batch_op:
            for column, parent in targets:
                batch_op.drop_constraint(f"fk_{table}_{column}_org", type_="foreignkey")
                batch_op.create_foreign_key(
                    op.f(f"fk_{table}_{column}_{parent}"),
                    parent,
                    [column, "org_id"],
                    ["id", "org_id"],
                    ondelete="CASCADE",
                )
