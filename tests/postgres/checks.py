import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest.mock import patch

from alembic import command, op
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import event, inspect, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.core.database import Base, SessionLocal, engine
from app.orm_models import (
    AdminAuditLogDB, AlertEventDB, PriceAlertDB, SimulationHistoryDB, UserDB, WatchlistItemDB,
)
from app.schemas.alerts import PriceAlertCreate
from app.services import admin
from app.services.alerts import create_alert
from app.services.auth import register_user
from app.services.watchlists import add_watchlist_item


CONFIG = Config("alembic.ini")
HEAD = ScriptDirectory.from_config(CONFIG).get_current_head()
OWNED = (WatchlistItemDB, PriceAlertDB, AlertEventDB, SimulationHistoryDB)
INDEXES = {"uq_price_alert_above_below", "uq_price_alert_percent_change", "uq_price_alert_range_exit"}


def user(name):
    return UserDB(userID=name, displayName=name, email=name + "@example.test", passwordHash="fixture")


def alert(owner, identifier):
    return PriceAlertDB(id=identifier, userID=owner, symbol="AAPL", condition="above", targetPrice=120)


def alert_event(owner, identifier):
    return AlertEventDB(userID=owner, alertID=identifier, symbol="AAPL", condition="above",
                        triggerPrice=125, triggeredAt=datetime(2026, 1, 1))


class PostgreSQLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(engine.dispose)
        with engine.connect() as conn:
            if not conn.scalar(text("SELECT current_database()")).startswith("mm12_") or inspect(conn).get_table_names():
                raise RuntimeError("Expected an empty disposable database")
        command.upgrade(CONFIG, "head")

    def setUp(self):
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE " + ", ".join(Base.metadata.tables)))

    def assert_revision(self, revision):
        with engine.connect() as conn:
            self.assertEqual(MigrationContext.configure(conn).get_current_revision(), revision)

    def test_clean_upgrade_and_full_round_trip(self):
        self.assert_revision(HEAD)
        self.assertEqual(set(inspect(engine).get_table_names()), set(Base.metadata.tables) | {"alembic_version"})
        try:
            command.downgrade(CONFIG, "base")
        except ProgrammingError:
            # A failed downgrade must leave the entire schema at head.
            self.assert_revision(HEAD)
            self.assertEqual(set(inspect(engine).get_table_names()), set(Base.metadata.tables) | {"alembic_version"})
            raise
        self.assert_revision(None)
        self.assertEqual(inspect(engine).get_table_names(), ["alembic_version"])
        command.upgrade(CONFIG, "head")
        self.assert_revision(HEAD)
        self.assert_cascades()

    def assert_cascades(self):
        for model in OWNED:
            keys = inspect(engine).get_foreign_keys(model.__tablename__)
            self.assertTrue(any(k["referred_table"] == "users" and k["options"].get("ondelete") == "CASCADE"
                                for k in keys))

    def test_upgrade_legacy_data_and_transactional_rollback(self):
        command.downgrade(CONFIG, "20260426_0012")
        with SessionLocal.begin() as db:
            db.add(user("owner"))
            db.add(WatchlistItemDB(userID="orphan", symbol="AAPL"))
        command.upgrade(CONFIG, "20261118_0013")
        with SessionLocal.begin() as db:
            self.assertEqual(db.query(WatchlistItemDB).count(), 0)
            db.add_all([alert("owner", "a"), alert("owner", "b")])
            db.flush()
            db.add(alert_event("owner", "b"))
        create_index = op.create_index

        def fail_after_first(*args, **kwargs):
            create_index(*args, **kwargs)
            raise RuntimeError("rollback probe")

        with patch.object(op, "create_index", side_effect=fail_after_first):
            with self.assertRaisesRegex(RuntimeError, "rollback probe"):
                command.upgrade(CONFIG, "head")
        self.assert_revision("20261118_0013")
        with SessionLocal() as db:
            self.assertEqual(db.query(PriceAlertDB).count(), 2)
            self.assertEqual(db.query(AlertEventDB).one().alertID, "b")
        self.assertFalse(INDEXES & {i["name"] for i in inspect(engine).get_indexes("price_alerts")})
        command.upgrade(CONFIG, "head")
        self.assert_revision(HEAD)
        self.assert_cascades()
        with SessionLocal() as db:
            self.assertEqual(db.query(PriceAlertDB).one().id, "a")
            self.assertEqual(db.query(AlertEventDB).one().alertID, "a")
        indexes = inspect(engine).get_indexes("price_alerts")
        self.assertEqual({i["name"] for i in indexes if i["unique"] and i["dialect_options"].get("postgresql_where")}, INDEXES)
        with self.assertRaises(IntegrityError), SessionLocal.begin() as db:
            db.add(alert("owner", "duplicate"))
        command.downgrade(CONFIG, "20261118_0013")
        self.assert_revision("20261118_0013")
        self.assertFalse(INDEXES & {i["name"] for i in inspect(engine).get_indexes("price_alerts")})
        command.upgrade(CONFIG, "head")
        self.assert_revision(HEAD)
        with SessionLocal() as db:
            self.assertEqual(db.query(PriceAlertDB).one().id, "a")
            self.assertEqual(db.query(AlertEventDB).one().alertID, "a")

    def test_ownership_cascades_and_admin_audit_rollback(self):
        with SessionLocal.begin() as db:
            db.add_all([user("first"), user("second"), user("admin")])
            db.flush()
            for owner in ("first", "second"):
                db.add_all([alert(owner, owner), WatchlistItemDB(userID=owner, symbol="AAPL"),
                            SimulationHistoryDB(userID=owner, simulationId=owner, assetSymbol="AAPL",
                                                projectionYears=10, initialAmount=100, totalInvested=100,
                                                baselineEndValue=120, pessimisticEndValue=80, optimisticEndValue=150,
                                                baselineGrowthPct=20, probabilityOfProfit=0.8)])
                db.flush()
                db.add(alert_event(owner, owner))
        with SessionLocal.begin() as db:
            db.execute(text('DELETE FROM users WHERE "userID" = :owner'), {"owner": "first"})
        with SessionLocal() as db:
            for model in OWNED:
                self.assertEqual(db.query(model).one().userID, "second")
            with patch.object(admin, "_stage_admin_action", side_effect=RuntimeError("audit failure")):
                with self.assertRaisesRegex(RuntimeError, "audit failure"):
                    admin.delete_user(db, db.get(UserDB, "second"), "admin")
        with SessionLocal() as db:
            self.assertIsNotNone(db.get(UserDB, "second"))
            for model in OWNED:
                self.assertEqual(db.query(model).one().userID, "second")
            self.assertEqual(db.query(AdminAuditLogDB).count(), 0)
            admin.delete_user(db, db.get(UserDB, "second"), "admin")
        with SessionLocal() as db:
            self.assertEqual(db.query(UserDB).one().userID, "admin")
            for model in OWNED:
                self.assertEqual(db.query(model).count(), 0)
            log = db.query(AdminAuditLogDB).one()
            self.assertEqual((log.action, log.adminUserID, log.targetUserID), ("delete_user", "admin", "second"))

    def race(self, operation, duplicate):
        barrier = Barrier(2, timeout=10)

        def write():
            with SessionLocal() as db:
                # Both service prechecks must finish before either INSERT can win.
                event.listen(db, "before_commit", lambda session: barrier.wait(), once=True)
                try:
                    operation(db)
                    return "created"
                except ValueError as exc:
                    self.assertIn(duplicate, str(exc))
                    self.assertTrue(db.is_active)
                    return "duplicate"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(write) for _ in range(2)]
            self.assertCountEqual([job.result(timeout=20) for job in results], ["created", "duplicate"])

    def test_concurrent_registration_watchlist_and_alerts(self):
        with patch("app.services.auth.send_signup_verification_email") as email:
            self.race(lambda db: register_user(db, "race@example.test", "FixturePassword123!", "Race"),
                      "Email already registered")
            email.assert_called_once()
        with SessionLocal() as db:
            owner = db.query(UserDB).one().userID
        self.race(lambda db: add_watchlist_item(db, owner, "aapl"), "Symbol already exists")
        with SessionLocal() as db:
            self.assertEqual(db.query(WatchlistItemDB).one().symbol, "AAPL")
        for payload in (
            PriceAlertCreate(symbol="AAPL", condition="above", targetPrice=120),
            PriceAlertCreate(symbol="AAPL", condition="below", targetPrice=80),
            PriceAlertCreate(symbol="BTC/USD", condition="percent_change", targetPrice=5, referencePrice=80000),
            PriceAlertCreate(symbol="BTC/USD", condition="range_exit", lowerBound=70000, upperBound=90000),
        ):
            with self.subTest(condition=payload.condition):
                self.race(lambda db: create_alert(db, owner, payload), "already have an alert")
                with SessionLocal() as db:
                    row = db.query(PriceAlertDB).filter_by(condition=payload.condition.value).one()
                    self.assertEqual((row.userID, row.symbol), (owner, payload.symbol))
