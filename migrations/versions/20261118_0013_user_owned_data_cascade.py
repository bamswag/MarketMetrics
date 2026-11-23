"""cascade deletion of user-owned data

Removes legacy orphaned rows, then enforces ownership for alerts, alert
events, watchlists, and simulation history.
"""

from typing import Optional

import sqlalchemy as sa
from alembic import op


revision = "20261118_0013"
down_revision = "20260426_0012"
branch_labels = None
depends_on = None


_NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}


def _foreign_key_name(
    table_name: str,
    constrained_column: str,
    referred_table: str,
) -> str:
    for foreign_key in sa.inspect(op.get_bind()).get_foreign_keys(table_name):
        if (
            foreign_key["constrained_columns"] == [constrained_column]
            and foreign_key["referred_table"] == referred_table
        ):
            return foreign_key["name"] or (
                f"fk_{table_name}_{constrained_column}_{referred_table}"
            )
    raise RuntimeError(
        f"Missing foreign key from {table_name}.{constrained_column} "
        f"to {referred_table}"
    )


def _remove_legacy_orphans() -> None:
    op.execute(
        sa.text(
            'DELETE FROM price_alerts '
            'WHERE NOT EXISTS ('
            'SELECT 1 FROM users WHERE users."userID" = price_alerts."userID"'
            ')'
        )
    )
    op.execute(
        sa.text(
            'DELETE FROM alert_events '
            'WHERE NOT EXISTS ('
            'SELECT 1 FROM users WHERE users."userID" = alert_events."userID"'
            ') OR NOT EXISTS ('
            'SELECT 1 FROM price_alerts WHERE price_alerts.id = alert_events."alertID"'
            ')'
        )
    )
    for table_name in ("watchlist_items", "simulation_history"):
        op.execute(
            sa.text(
                f'DELETE FROM {table_name} '
                f'WHERE NOT EXISTS ('
                f'SELECT 1 FROM users '
                f'WHERE users."userID" = {table_name}."userID"'
                f')'
            )
        )


def _replace_user_foreign_key(
    table_name: str,
    constraint_name: str,
    ondelete: Optional[str],
) -> None:
    existing_name = _foreign_key_name(table_name, "userID", "users")
    with op.batch_alter_table(
        table_name,
        naming_convention=_NAMING_CONVENTION,
    ) as batch_op:
        batch_op.drop_constraint(existing_name, type_="foreignkey")
        batch_op.create_foreign_key(
            constraint_name,
            "users",
            ["userID"],
            ["userID"],
            ondelete=ondelete,
        )


def upgrade() -> None:
    _remove_legacy_orphans()
    _replace_user_foreign_key(
        "price_alerts",
        "fk_price_alerts_user_id_users",
        "CASCADE",
    )
    _replace_user_foreign_key(
        "alert_events",
        "fk_alert_events_user_id_users",
        "CASCADE",
    )
    with op.batch_alter_table("watchlist_items") as batch_op:
        batch_op.create_foreign_key(
            "fk_watchlist_items_user_id_users",
            "users",
            ["userID"],
            ["userID"],
            ondelete="CASCADE",
        )
    with op.batch_alter_table("simulation_history") as batch_op:
        batch_op.create_foreign_key(
            "fk_simulation_history_user_id_users",
            "users",
            ["userID"],
            ["userID"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("simulation_history") as batch_op:
        batch_op.drop_constraint(
            "fk_simulation_history_user_id_users",
            type_="foreignkey",
        )
    with op.batch_alter_table("watchlist_items") as batch_op:
        batch_op.drop_constraint(
            "fk_watchlist_items_user_id_users",
            type_="foreignkey",
        )
    _replace_user_foreign_key(
        "alert_events",
        "fk_alert_events_user_id_users",
        None,
    )
    _replace_user_foreign_key(
        "price_alerts",
        "fk_price_alerts_user_id_users",
        None,
    )
