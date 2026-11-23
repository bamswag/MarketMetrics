"""enforce condition-specific price alert uniqueness

Revision ID: 20261122_0014
Revises: 20261118_0013
"""

import sqlalchemy as sa
from alembic import op


revision = "20261122_0014"
down_revision = "20261118_0013"
branch_labels = None
depends_on = None


INDEXES = (
    (
        "uq_price_alert_above_below",
        ["userID", "symbol", "condition", "targetPrice"],
        "condition IN ('above', 'below')",
    ),
    (
        "uq_price_alert_percent_change",
        ["userID", "symbol", "condition", "targetPrice", "referencePrice"],
        "condition = 'percent_change'",
    ),
    (
        "uq_price_alert_range_exit",
        ["userID", "symbol", "condition", "lowerBound", "upperBound"],
        "condition = 'range_exit'",
    ),
)


def _duplicate_key(row):
    common = (row.userID, row.symbol, row.condition)
    if row.condition in ("above", "below"):
        return common + (row.targetPrice,)
    if row.condition == "percent_change":
        return common + (row.targetPrice, row.referencePrice)
    if row.condition == "range_exit":
        return common + (row.lowerBound, row.upperBound)
    return None


def _reconcile_duplicates() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            'SELECT id, "userID", symbol, condition, "targetPrice", '
            '"referencePrice", "lowerBound", "upperBound", "createdAt" '
            'FROM price_alerts ORDER BY "createdAt" ASC, id ASC'
        )
    ).mappings()
    survivors = {}
    for row in rows:
        key = _duplicate_key(row)
        if key is None:
            continue
        survivor_id = survivors.setdefault(key, row.id)
        if survivor_id == row.id:
            continue
        connection.execute(
            sa.text('UPDATE alert_events SET "alertID" = :survivor WHERE "alertID" = :duplicate'),
            {"survivor": survivor_id, "duplicate": row.id},
        )
        connection.execute(
            sa.text("DELETE FROM price_alerts WHERE id = :duplicate"),
            {"duplicate": row.id},
        )


def upgrade() -> None:
    _reconcile_duplicates()
    for name, columns, predicate in INDEXES:
        op.create_index(
            name,
            "price_alerts",
            columns,
            unique=True,
            sqlite_where=sa.text(predicate),
            postgresql_where=sa.text(predicate),
        )


def downgrade() -> None:
    for name, _, _ in reversed(INDEXES):
        op.drop_index(name, table_name="price_alerts")
