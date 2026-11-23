import os
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError


class ConcurrentCreateMigrationTests(unittest.TestCase):
    def setUp(self):
        file_descriptor, self.database_path = tempfile.mkstemp(suffix=".db")
        os.close(file_descriptor)
        self.database_url = f"sqlite:///{self.database_path}"
        self.alembic_config = Config("alembic.ini")
        self.alembic_config.set_main_option("sqlalchemy.url", self.database_url)
        with self._database_environment():
            command.upgrade(self.alembic_config, "20261118_0013")
        self.engine = create_engine(self.database_url)

    def tearDown(self):
        self.engine.dispose()
        os.unlink(self.database_path)

    @contextmanager
    def _database_environment(self):
        with patch.dict(os.environ, {"DATABASE_URL": self.database_url}):
            yield

    def _seed_duplicates(self):
        older = datetime(2026, 1, 1)
        newer = older + timedelta(days=1)
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO users ("userID", email, "passwordHash", "displayName", "createdAt") '
                    "VALUES ('user-1', 'duplicates@example.com', 'unused', 'Duplicates', :created)"
                ),
                {"created": older},
            )
            rows = (
                ("above-old", "AAPL", "above", 200, None, None, None, older),
                ("above-new", "AAPL", "above", 200, None, None, None, newer),
                ("percent-old", "BTC/USD", "percent_change", 5, 80000, None, None, older),
                ("percent-new", "BTC/USD", "percent_change", 5, 80000, None, None, newer),
                ("range-old", "BTC/USD", "range_exit", None, None, 70000, 90000, older),
                ("range-new", "BTC/USD", "range_exit", None, None, 70000, 90000, newer),
            )
            for row in rows:
                connection.execute(
                    text(
                        'INSERT INTO price_alerts '
                        '(id, "userID", symbol, condition, "targetPrice", "referencePrice", '
                        '"lowerBound", "upperBound", "isActive", "createdAt", "updatedAt") '
                        'VALUES (:id, \'user-1\', :symbol, :condition, :target, :reference, '
                        ':lower, :upper, 1, :created, :created)'
                    ),
                    {
                        "id": row[0],
                        "symbol": row[1],
                        "condition": row[2],
                        "target": row[3],
                        "reference": row[4],
                        "lower": row[5],
                        "upper": row[6],
                        "created": row[7],
                    },
                )
            connection.execute(
                text(
                    'INSERT INTO alert_events '
                    '(id, "alertID", "userID", symbol, condition, "targetPrice", '
                    '"triggerPrice", "triggeredAt", "createdAt") '
                    "VALUES ('event-new', 'above-new', 'user-1', 'AAPL', 'above', 200, 201, :created, :created)"
                ),
                {"created": newer},
            )

    def test_upgrade_keeps_oldest_alerts_moves_events_and_enforces_unique_keys(self):
        self._seed_duplicates()

        with self._database_environment():
            command.upgrade(self.alembic_config, "head")

        with self.engine.begin() as connection:
            self.assertEqual(connection.scalar(text("SELECT COUNT(*) FROM price_alerts")), 3)
            surviving_ids = {
                row[0] for row in connection.execute(text("SELECT id FROM price_alerts"))
            }
            self.assertEqual(
                surviving_ids,
                {"above-old", "percent-old", "range-old"},
            )
            self.assertEqual(
                connection.scalar(
                    text("SELECT \"alertID\" FROM alert_events WHERE id = 'event-new'")
                ),
                "above-old",
            )

        index_names = {index["name"] for index in inspect(self.engine).get_indexes("price_alerts")}
        self.assertTrue(
            {
                "uq_price_alert_above_below",
                "uq_price_alert_percent_change",
                "uq_price_alert_range_exit",
            }.issubset(index_names)
        )

        duplicate_inserts = (
            ("above-duplicate", "AAPL", "above", 200, None, None, None),
            ("percent-duplicate", "BTC/USD", "percent_change", 5, 80000, None, None),
            ("range-duplicate", "BTC/USD", "range_exit", None, None, 70000, 90000),
        )
        for row in duplicate_inserts:
            with self.subTest(condition=row[2]), self.assertRaises(IntegrityError):
                with self.engine.begin() as connection:
                    connection.execute(
                        text(
                            'INSERT INTO price_alerts '
                            '(id, "userID", symbol, condition, "targetPrice", "referencePrice", '
                            '"lowerBound", "upperBound", "isActive", "createdAt", "updatedAt") '
                            'VALUES (:id, \'user-1\', :symbol, :condition, :target, :reference, '
                            ':lower, :upper, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)'
                        ),
                        {
                            "id": row[0],
                            "symbol": row[1],
                            "condition": row[2],
                            "target": row[3],
                            "reference": row[4],
                            "lower": row[5],
                            "upper": row[6],
                        },
                    )

    def test_downgrade_removes_only_concurrent_create_indexes(self):
        with self._database_environment():
            command.upgrade(self.alembic_config, "head")
            command.downgrade(self.alembic_config, "20261118_0013")

        index_names = {index["name"] for index in inspect(self.engine).get_indexes("price_alerts")}
        self.assertFalse(
            {
                "uq_price_alert_above_below",
                "uq_price_alert_percent_change",
                "uq_price_alert_range_exit",
            } & index_names
        )
        self.assertIn("idx_price_alert_user_symbol_active", index_names)


if __name__ == "__main__":
    unittest.main()
