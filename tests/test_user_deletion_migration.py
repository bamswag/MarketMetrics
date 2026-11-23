import os
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.orm_models.admin_audit_log import AdminAuditLogDB
from app.orm_models.alert_event import AlertEventDB
from app.orm_models.price_alert import PriceAlertDB
from app.orm_models.simulation_history import SimulationHistoryDB
from app.orm_models.user import UserDB
from app.orm_models.watchlist_item import WatchlistItemDB


class UserDeletionMigrationTests(unittest.TestCase):
    def setUp(self):
        file_descriptor, self.database_path = tempfile.mkstemp(suffix=".db")
        os.close(file_descriptor)
        self.database_url = f"sqlite:///{self.database_path}"
        self.alembic_config = Config("alembic.ini")
        self.alembic_config.set_main_option("sqlalchemy.url", self.database_url)
        with self._database_environment():
            command.upgrade(self.alembic_config, "20260426_0012")
        self.engine = create_engine(self.database_url)
        self.SessionLocal = sessionmaker(bind=self.engine)

    def tearDown(self):
        self.engine.dispose()
        os.unlink(self.database_path)

    @contextmanager
    def _database_environment(self):
        with patch.dict(os.environ, {"DATABASE_URL": self.database_url}):
            yield

    @staticmethod
    def _user(user_id: str) -> UserDB:
        return UserDB(
            userID=user_id,
            email=f"{user_id}@example.com",
            passwordHash="not-used",
            displayName=user_id,
            createdAt=datetime.utcnow(),
        )

    @staticmethod
    def _simulation(user_id: str, simulation_id: str) -> SimulationHistoryDB:
        return SimulationHistoryDB(
            simulationId=simulation_id,
            userID=user_id,
            assetSymbol="AAPL",
            assetName="Apple Inc.",
            projectionYears=10,
            initialAmount=1000,
            monthlyContribution=100,
            inflationRate=2,
            totalInvested=13000,
            baselineEndValue=18000,
            pessimisticEndValue=10000,
            optimisticEndValue=25000,
            baselineGrowthPct=38.46,
            probabilityOfProfit=75,
        )

    def _seed_valid_and_orphaned_rows(self):
        with self.SessionLocal() as db:
            db.add(self._user("valid-user"))
            db.add_all(
                [
                    WatchlistItemDB(userID="valid-user", symbol="AAPL"),
                    WatchlistItemDB(userID="missing-user", symbol="MSFT"),
                    self._simulation("valid-user", "valid-simulation"),
                    self._simulation("missing-user", "orphan-simulation"),
                    PriceAlertDB(
                        id="valid-alert",
                        userID="valid-user",
                        symbol="AAPL",
                        condition="above",
                        targetPrice=250,
                    ),
                    PriceAlertDB(
                        id="orphan-alert",
                        userID="missing-user",
                        symbol="MSFT",
                        condition="above",
                        targetPrice=500,
                    ),
                    AdminAuditLogDB(
                        id="retained-audit",
                        adminUserID="valid-user",
                        targetUserID="valid-user",
                        action="delete_user",
                        details="retained",
                    ),
                ]
            )
            db.commit()
            db.add_all(
                [
                    AlertEventDB(
                        id="valid-event",
                        alertID="valid-alert",
                        userID="valid-user",
                        symbol="AAPL",
                        condition="above",
                        targetPrice=250,
                        triggerPrice=251,
                        triggeredAt=datetime.utcnow(),
                    ),
                    AlertEventDB(
                        id="orphan-event",
                        alertID="orphan-alert",
                        userID="missing-user",
                        symbol="MSFT",
                        condition="above",
                        targetPrice=500,
                        triggerPrice=501,
                        triggeredAt=datetime.utcnow(),
                    ),
                    AlertEventDB(
                        id="orphan-alert-event",
                        alertID="orphan-alert",
                        userID="valid-user",
                        symbol="MSFT",
                        condition="above",
                        targetPrice=500,
                        triggerPrice=501,
                        triggeredAt=datetime.utcnow(),
                    ),
                ]
            )
            db.commit()

    @staticmethod
    def _user_foreign_key(table_name: str, inspector):
        return next(
            foreign_key
            for foreign_key in inspector.get_foreign_keys(table_name)
            if foreign_key["constrained_columns"] == ["userID"]
        )

    def test_upgrade_removes_orphans_and_cascades_direct_user_deletion(self):
        self._seed_valid_and_orphaned_rows()

        with self._database_environment():
            command.upgrade(self.alembic_config, "head")

        inspector = inspect(self.engine)
        for table_name in (
            "price_alerts",
            "alert_events",
            "watchlist_items",
            "simulation_history",
        ):
            foreign_key = self._user_foreign_key(table_name, inspector)
            self.assertEqual(foreign_key["referred_table"], "users")
            self.assertEqual(foreign_key["options"].get("ondelete"), "CASCADE")

        with self.engine.begin() as connection:
            for table_name in (
                "alert_events",
                "price_alerts",
                "watchlist_items",
                "simulation_history",
            ):
                orphan_count = connection.scalar(
                    text(f'SELECT COUNT(*) FROM {table_name} WHERE "userID" = :user_id'),
                    {"user_id": "missing-user"},
                )
                self.assertEqual(orphan_count, 0)
            self.assertEqual(
                connection.scalar(
                    text(
                        'SELECT COUNT(*) FROM alert_events '
                        'WHERE "alertID" = :alert_id'
                    ),
                    {"alert_id": "orphan-alert"},
                ),
                0,
            )

            connection.execute(text("PRAGMA foreign_keys=ON"))
            connection.execute(
                text('DELETE FROM users WHERE "userID" = :user_id'),
                {"user_id": "valid-user"},
            )
            for table_name in (
                "alert_events",
                "price_alerts",
                "watchlist_items",
                "simulation_history",
            ):
                owned_count = connection.scalar(
                    text(f'SELECT COUNT(*) FROM {table_name} WHERE "userID" = :user_id'),
                    {"user_id": "valid-user"},
                )
                self.assertEqual(owned_count, 0)
            self.assertEqual(
                connection.scalar(text("SELECT COUNT(*) FROM admin_audit_logs")),
                1,
            )

    def test_downgrade_restores_previous_foreign_key_shape(self):
        with self._database_environment():
            command.upgrade(self.alembic_config, "head")
            command.downgrade(self.alembic_config, "20260426_0012")

        inspector = inspect(self.engine)
        for table_name in ("price_alerts", "alert_events"):
            foreign_key = self._user_foreign_key(table_name, inspector)
            self.assertIsNone(foreign_key["options"].get("ondelete"))
        for table_name in ("watchlist_items", "simulation_history"):
            self.assertFalse(
                any(
                    foreign_key["constrained_columns"] == ["userID"]
                    for foreign_key in inspector.get_foreign_keys(table_name)
                )
            )


if __name__ == "__main__":
    unittest.main()
