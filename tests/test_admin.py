from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event

from app.core.auth import hash_password
from app.main import app
from app.orm_models.admin_audit_log import AdminAuditLogDB
from app.orm_models.alert_event import AlertEventDB
from app.orm_models.price_alert import PriceAlertDB
from app.orm_models.simulation_history import SimulationHistoryDB
from app.orm_models.user import UserDB
from app.orm_models.watchlist_item import WatchlistItemDB
from app.schemas.admin import AdminUserUpdate
from app.services import admin as admin_service

try:
    from test_auth import BaseAPITestCase, TEST_PASSWORD
except ModuleNotFoundError:
    from tests.test_auth import BaseAPITestCase, TEST_PASSWORD


class AdminMutationTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.admin_id = str(uuid4())
        self.target_id = str(uuid4())
        with self.TestingSessionLocal() as db:
            db.add_all(
                [
                    self._user(
                        user_id=self.admin_id,
                        email="audit-admin@example.com",
                        display_name="Audit Admin",
                        is_admin=True,
                    ),
                    self._user(
                        user_id=self.target_id,
                        email="audit-user@example.com",
                        display_name="Audit User",
                    ),
                ]
            )
            db.commit()

        login_response = self.client.post(
            "/auth/login",
            data={"username": "audit-admin@example.com", "password": TEST_PASSWORD},
        )
        self.assertEqual(login_response.status_code, 200)
        self.admin_headers = self.auth_headers(login_response.json()["access_token"])

    @staticmethod
    def _user(
        *,
        user_id: str,
        email: str,
        display_name: str,
        is_admin: bool = False,
        is_active: bool = True,
    ) -> UserDB:
        return UserDB(
            userID=user_id,
            email=email,
            passwordHash=hash_password(TEST_PASSWORD),
            displayName=display_name,
            primaryAuthProvider="password",
            passwordAuthEnabled=True,
            sessionVersion=1,
            isAdmin=is_admin,
            isActive=is_active,
            createdAt=datetime.utcnow(),
        )

    @contextmanager
    def _failing_audit_insert(self):
        def fail_audit_insert(_mapper, _connection, _target):
            raise RuntimeError("simulated audit insert failure")

        event.listen(AdminAuditLogDB, "before_insert", fail_audit_insert)
        try:
            yield
        finally:
            event.remove(AdminAuditLogDB, "before_insert", fail_audit_insert)

    @contextmanager
    def _failing_price_alert_cleanup(self):
        def fail_price_alert_delete(_connection, _cursor, statement, *_args):
            if statement.lstrip().upper().startswith("DELETE FROM PRICE_ALERTS"):
                raise RuntimeError("simulated owned-data cleanup failure")

        event.listen(self.engine, "before_cursor_execute", fail_price_alert_delete)
        try:
            yield
        finally:
            event.remove(self.engine, "before_cursor_execute", fail_price_alert_delete)

    def _assert_audit_failure_rolls_back(self, mutation, assert_original_state):
        with self.TestingSessionLocal() as db:
            target = db.get(UserDB, self.target_id)
            with self._failing_audit_insert():
                with self.assertRaisesRegex(RuntimeError, "simulated audit insert failure"):
                    mutation(db, target)

            # A transaction helper must leave the caller's session reusable.
            self.assertEqual(db.query(UserDB).count(), 2)

        with self.TestingSessionLocal() as verification_db:
            target = verification_db.get(UserDB, self.target_id)
            assert_original_state(target)
            self.assertEqual(verification_db.query(AdminAuditLogDB).count(), 0)

    def _add_owned_records(self) -> None:
        alert_id = str(uuid4())
        with self.TestingSessionLocal() as db:
            db.add_all(
                [
                    WatchlistItemDB(userID=self.target_id, symbol="AAPL"),
                    WatchlistItemDB(userID=self.target_id, symbol="MSFT"),
                    SimulationHistoryDB(
                        simulationId=str(uuid4()),
                        userID=self.target_id,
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
                    ),
                    PriceAlertDB(
                        id=alert_id,
                        userID=self.target_id,
                        symbol="AAPL",
                        condition="above",
                        targetPrice=250,
                    ),
                    AlertEventDB(
                        alertID=alert_id,
                        userID=self.target_id,
                        symbol="AAPL",
                        condition="above",
                        targetPrice=250,
                        triggerPrice=251,
                        triggeredAt=datetime.utcnow(),
                    ),
                ]
            )
            db.commit()

    def _assert_owned_record_counts(self, expected: int) -> None:
        with self.TestingSessionLocal() as db:
            self.assertEqual(
                db.query(WatchlistItemDB).filter_by(userID=self.target_id).count(),
                expected * 2,
            )
            self.assertEqual(
                db.query(SimulationHistoryDB).filter_by(userID=self.target_id).count(),
                expected,
            )
            self.assertEqual(
                db.query(PriceAlertDB).filter_by(userID=self.target_id).count(),
                expected,
            )
            self.assertEqual(
                db.query(AlertEventDB).filter_by(userID=self.target_id).count(),
                expected,
            )

    def test_successful_admin_mutations_create_matching_audit_records(self):
        with patch(
            "app.services.admin.send_signup_verification_email",
            return_value=False,
        ), patch(
            "app.services.admin.send_password_reset_email",
            return_value=False,
        ):
            update_response = self.client.patch(
                f"/admin/users/{self.target_id}",
                json={"displayName": "Updated User"},
                headers=self.admin_headers,
            )
            status_response = self.client.patch(
                f"/admin/users/{self.target_id}/status",
                json={"active": False},
                headers=self.admin_headers,
            )
            logout_response = self.client.post(
                f"/admin/users/{self.target_id}/force-logout",
                headers=self.admin_headers,
            )
            promote_response = self.client.post(
                f"/admin/users/{self.target_id}/promote",
                headers=self.admin_headers,
            )
            demote_response = self.client.post(
                f"/admin/users/{self.target_id}/demote",
                headers=self.admin_headers,
            )
            verification_response = self.client.post(
                f"/admin/users/{self.target_id}/resend-verification",
                headers=self.admin_headers,
            )
            reset_response = self.client.post(
                f"/admin/users/{self.target_id}/send-password-reset",
                headers=self.admin_headers,
            )
            delete_response = self.client.delete(
                f"/admin/users/{self.target_id}",
                headers=self.admin_headers,
            )

        for response in (
            update_response,
            status_response,
            logout_response,
            promote_response,
            demote_response,
            verification_response,
            reset_response,
            delete_response,
        ):
            self.assertEqual(response.status_code, 200)

        self.assertEqual(update_response.json()["displayName"], "Updated User")
        self.assertFalse(status_response.json()["isActive"])
        self.assertEqual(logout_response.json()["sessionVersion"], 2)
        self.assertTrue(promote_response.json()["isAdmin"])
        self.assertFalse(demote_response.json()["isAdmin"])
        self.assertEqual(delete_response.json(), {"message": "User deleted."})

        audit_response = self.client.get("/admin/audit-logs?pageSize=20", headers=self.admin_headers)
        self.assertEqual(audit_response.status_code, 200)
        audit_items = audit_response.json()["items"]
        self.assertEqual(len(audit_items), 8)
        self.assertEqual(
            {item["action"] for item in audit_items},
            {
                "update_user",
                "deactivate_user",
                "force_logout",
                "promote_to_admin",
                "demote_from_admin",
                "resend_verification",
                "send_password_reset",
                "delete_user",
            },
        )
        self.assertTrue(all(item["adminUserID"] == self.admin_id for item in audit_items))
        self.assertTrue(all(item["targetUserID"] == self.target_id for item in audit_items))
        details_by_action = {item["action"]: item["details"] for item in audit_items}
        self.assertEqual(details_by_action["update_user"], "Updated fields: displayName")
        self.assertEqual(details_by_action["delete_user"], "Deleted account: audit-user@example.com")

    def test_no_op_updates_do_not_create_audit_records(self):
        update_response = self.client.patch(
            f"/admin/users/{self.target_id}",
            json={"displayName": "Audit User"},
            headers=self.admin_headers,
        )
        status_response = self.client.patch(
            f"/admin/users/{self.target_id}/status",
            json={"active": True},
            headers=self.admin_headers,
        )

        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(status_response.status_code, 200)
        with self.TestingSessionLocal() as db:
            self.assertEqual(db.query(AdminAuditLogDB).count(), 0)

    def test_profile_change_rolls_back_when_audit_insert_fails(self):
        self._assert_audit_failure_rolls_back(
            lambda db, target: admin_service.update_user_admin(
                db,
                target,
                AdminUserUpdate(displayName="Changed Name"),
                self.admin_id,
            ),
            lambda target: self.assertEqual(target.displayName, "Audit User"),
        )

    def test_status_change_rolls_back_when_audit_insert_fails(self):
        self._assert_audit_failure_rolls_back(
            lambda db, target: admin_service.set_account_status(db, target, False, self.admin_id),
            lambda target: self.assertTrue(target.isActive),
        )

    def test_force_logout_rolls_back_when_audit_insert_fails(self):
        self._assert_audit_failure_rolls_back(
            lambda db, target: admin_service.force_logout(db, target, self.admin_id),
            lambda target: self.assertEqual(target.sessionVersion, 1),
        )

    def test_promotion_rolls_back_when_audit_insert_fails(self):
        self._assert_audit_failure_rolls_back(
            lambda db, target: admin_service.promote_user(db, target, self.admin_id),
            lambda target: self.assertFalse(target.isAdmin),
        )

    def test_demotion_rolls_back_when_audit_insert_fails(self):
        with self.TestingSessionLocal() as db:
            target = db.get(UserDB, self.target_id)
            target.isAdmin = True
            db.commit()

        self._assert_audit_failure_rolls_back(
            lambda db, target: admin_service.demote_user(db, target, self.admin_id),
            lambda target: self.assertTrue(target.isAdmin),
        )

    def test_verification_token_rolls_back_and_email_is_not_sent_when_audit_fails(self):
        with patch("app.services.admin.send_signup_verification_email") as send_email:
            self._assert_audit_failure_rolls_back(
                lambda db, target: admin_service.resend_verification(db, target, self.admin_id),
                lambda target: self.assertIsNone(target.signupVerificationTokenHash),
            )

        send_email.assert_not_called()

    def test_password_reset_token_rolls_back_and_email_is_not_sent_when_audit_fails(self):
        with patch("app.services.admin.send_password_reset_email") as send_email:
            self._assert_audit_failure_rolls_back(
                lambda db, target: admin_service.send_password_reset_admin(db, target, self.admin_id),
                lambda target: self.assertIsNone(target.passwordResetTokenHash),
            )

        send_email.assert_not_called()

    def test_user_deletion_rolls_back_when_audit_insert_fails(self):
        self._add_owned_records()

        with self.TestingSessionLocal() as db:
            target = db.get(UserDB, self.target_id)
            with self._failing_audit_insert():
                with self.assertRaisesRegex(RuntimeError, "simulated audit insert failure"):
                    admin_service.delete_user(db, target, self.admin_id)

            self.assertEqual(db.query(UserDB).count(), 2)

        with self.TestingSessionLocal() as db:
            self.assertIsNotNone(db.get(UserDB, self.target_id))
            self.assertEqual(db.query(AdminAuditLogDB).count(), 0)
        self._assert_owned_record_counts(1)

    def test_user_deletion_rolls_back_when_owned_data_cleanup_fails(self):
        self._add_owned_records()

        with self.TestingSessionLocal() as db:
            target = db.get(UserDB, self.target_id)
            with self._failing_price_alert_cleanup():
                with self.assertRaisesRegex(
                    RuntimeError,
                    "simulated owned-data cleanup failure",
                ):
                    admin_service.delete_user(db, target, self.admin_id)

            db.commit()

        with self.TestingSessionLocal() as db:
            self.assertIsNotNone(db.get(UserDB, self.target_id))
            self.assertEqual(db.query(AdminAuditLogDB).count(), 0)
        self._assert_owned_record_counts(1)

    def test_user_deletion_removes_owned_records_and_retains_audit(self):
        self._add_owned_records()

        response = self.client.delete(
            f"/admin/users/{self.target_id}",
            headers=self.admin_headers,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "User deleted."})
        with self.TestingSessionLocal() as db:
            self.assertIsNone(db.get(UserDB, self.target_id))
            audit = db.query(AdminAuditLogDB).one()
            self.assertEqual(audit.adminUserID, self.admin_id)
            self.assertEqual(audit.targetUserID, self.target_id)
            self.assertEqual(audit.action, "delete_user")
            self.assertEqual(audit.details, "Deleted account: audit-user@example.com")
        self._assert_owned_record_counts(0)

    def test_verification_email_runs_after_token_and_audit_commit(self):
        def verify_committed_state(_email, _display_name, _url):
            with self.TestingSessionLocal() as db:
                target = db.get(UserDB, self.target_id)
                self.assertIsNotNone(target.signupVerificationTokenHash)
                audit = db.query(AdminAuditLogDB).one()
                self.assertEqual(audit.action, "resend_verification")
            return False

        with patch(
            "app.services.admin.send_signup_verification_email",
            side_effect=verify_committed_state,
        ):
            response = self.client.post(
                f"/admin/users/{self.target_id}/resend-verification",
                headers=self.admin_headers,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["userID"], self.target_id)

    def test_password_reset_email_runs_after_token_and_audit_commit(self):
        def verify_committed_state(_email, _display_name, _url):
            with self.TestingSessionLocal() as db:
                target = db.get(UserDB, self.target_id)
                self.assertIsNotNone(target.passwordResetTokenHash)
                audit = db.query(AdminAuditLogDB).one()
                self.assertEqual(audit.action, "send_password_reset")
            return False

        with patch(
            "app.services.admin.send_password_reset_email",
            side_effect=verify_committed_state,
        ):
            response = self.client.post(
                f"/admin/users/{self.target_id}/send-password-reset",
                headers=self.admin_headers,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "Password reset email sent."})

    def test_admin_route_returns_generic_500_and_rolls_back_on_audit_failure(self):
        with self._failing_audit_insert(), TestClient(app, raise_server_exceptions=False) as client:
            response = client.patch(
                f"/admin/users/{self.target_id}/status",
                json={"active": False},
                headers=self.admin_headers,
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"detail": "Internal server error. Check backend logs for details."})
        with self.TestingSessionLocal() as db:
            self.assertTrue(db.get(UserDB, self.target_id).isActive)
            self.assertEqual(db.query(AdminAuditLogDB).count(), 0)

    def test_admin_self_protections_and_non_admin_authorization_remain_unchanged(self):
        target_login = self.client.post(
            "/auth/login",
            data={"username": "audit-user@example.com", "password": TEST_PASSWORD},
        )
        target_headers = self.auth_headers(target_login.json()["access_token"])

        forbidden_response = self.client.delete(
            f"/admin/users/{self.admin_id}",
            headers=target_headers,
        )
        missing_response = self.client.delete(
            "/admin/users/missing-user",
            headers=self.admin_headers,
        )

        self_deactivate = self.client.patch(
            f"/admin/users/{self.admin_id}/status",
            json={"active": False},
            headers=self.admin_headers,
        )
        self_demote = self.client.post(
            f"/admin/users/{self.admin_id}/demote",
            headers=self.admin_headers,
        )
        self_delete = self.client.delete(
            f"/admin/users/{self.admin_id}",
            headers=self.admin_headers,
        )

        self.assertEqual(forbidden_response.status_code, 403)
        self.assertEqual(missing_response.status_code, 404)
        self.assertEqual(self_deactivate.status_code, 400)
        self.assertEqual(self_demote.status_code, 400)
        self.assertEqual(self_delete.status_code, 400)


if __name__ == "__main__":
    import unittest

    unittest.main()
