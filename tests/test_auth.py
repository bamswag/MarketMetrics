import os
import hashlib
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import ANY, AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.core.websocket_auth as ws_auth_module
import app.orm_models  # noqa: F401
from app.api.routes import websocket_quotes as ws_quotes_router
from app.core.config import settings
from app.core.auth import hash_password
from app.core.database import Base
from app.core.db_dependencies import get_db
from app.main import app
from app.orm_models.user import UserDB
from app.orm_models.google_oauth_state import GoogleOAuthStateDB
from app.services.auth import GoogleAuthError, consume_google_oauth_state
from app.services import email as email_service
from app.services import market_overview as market_overview_service
from app.services import price_history as price_history_service
from app.services import quotes as quotes_service

try:
    import joblib  # noqa: F401
    import numpy  # noqa: F401
    import pandas  # noqa: F401
    import sklearn  # noqa: F401

    ML_DEPENDENCIES_AVAILABLE = True
except Exception:
    ML_DEPENDENCIES_AVAILABLE = False


TEST_PASSWORD = "Password123!"
NEW_TEST_PASSWORD = "Newpassword123!"
ANOTHER_TEST_PASSWORD = "Anotherpassword123!"
BRAND_NEW_PASSWORD = "Brandnewpass123!"
PASSWORD_POLICY_MESSAGE = (
    "Choose a password with at least 8 characters, including one number and one special character."
)


class BaseAPITestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db_fd, cls.db_path = tempfile.mkstemp(suffix=".db")
        database_url = f"sqlite:///{cls.db_path}"
        cls.engine = create_engine(database_url, connect_args={"check_same_thread": False})
        cls.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)
        Base.metadata.create_all(bind=cls.engine)

        def override_get_db():
            db = cls.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db

        cls.original_ws_auth_session_local = ws_auth_module.SessionLocal
        cls.original_ws_quotes_session_local = ws_quotes_router.SessionLocal
        ws_auth_module.SessionLocal = cls.TestingSessionLocal
        ws_quotes_router.SessionLocal = cls.TestingSessionLocal

        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        app.dependency_overrides.clear()
        ws_auth_module.SessionLocal = cls.original_ws_auth_session_local
        ws_quotes_router.SessionLocal = cls.original_ws_quotes_session_local
        cls.engine.dispose()
        os.close(cls.db_fd)
        os.unlink(cls.db_path)

    def setUp(self):
        with self.TestingSessionLocal() as db:
            for table in reversed(Base.metadata.sorted_tables):
                db.execute(table.delete())
            db.commit()
        quotes_service._quote_cache.clear()
        quotes_service._quote_locks.clear()
        price_history_service._history_cache.clear()
        price_history_service._history_locks.clear()
        market_overview_service._movers_cache.clear()
        market_overview_service._movers_cache_locks.clear()
        market_overview_service._featured_mover_cache.clear()
        market_overview_service._featured_mover_cache_locks.clear()

    def register_and_login(self, email="tester@example.com", password=TEST_PASSWORD, display_name="Tester"):
        with patch("app.services.auth.send_signup_verification_email", return_value=True):
            register_response = self.client.post(
                "/auth/register",
                json={
                    "email": email,
                    "password": password,
                    "displayName": display_name,
                    "acceptedTerms": True,
                },
            )
        self.assertEqual(register_response.status_code, 201)

        login_response = self.client.post(
            "/auth/login",
            data={"username": email, "password": password},
        )
        self.assertEqual(login_response.status_code, 200)
        return login_response.json()["access_token"]

    def auth_headers(self, token: str):
        return {"Authorization": f"Bearer {token}"}


def _generate_synthetic_rows(start_day: date, count: int, start_price: float, slope: float):
    rows = []
    current_day = start_day
    current_price = start_price
    index = 0
    while len(rows) < count:
        if current_day.weekday() < 5:
            close = round(current_price, 4)
            rows.append(
                {
                    "date": current_day,
                    "open": round(close * 0.998, 4),
                    "high": round(close * 1.01, 4),
                    "low": round(close * 0.99, 4),
                    "close": close,
                    "volume": 1_000_000 + (index * 1000),
                }
            )
            current_price *= 1 + slope + (0.0008 if index % 7 == 0 else -0.0002)
            index += 1
        current_day += timedelta(days=1)
    return rows


class EmailClientTests(unittest.TestCase):
    @patch.dict(os.environ, {"BREVO_API_KEY": "fixture", "BREVO_TIMEOUT_SECONDS": "3"})
    def test_shared_client_handles_failures_and_closes_once(self):
        address = "fixture@example.com"
        link = "https://example.com/reset-password/private-token"
        with patch("app.services.email.httpx.Client") as factory:
            client = factory.return_value
            client.post.side_effect = [
                httpx.ReadTimeout("private-token"),
                httpx.Response(503, text=address, request=httpx.Request("POST", "https://example.com")),
                httpx.Response(
                    201,
                    json={"messageId": address},
                    request=httpx.Request("POST", "https://example.com"),
                ),
                httpx.Response(201, content=b"", request=httpx.Request("POST", "https://example.com")),
            ]
            email_service.start_brevo_client()
            try:
                with self.assertLogs(email_service.logger) as logs:
                    self.assertFalse(email_service.send_signup_verification_email(address, "Test", link))
                    self.assertFalse(email_service.send_password_reset_email(address, "Test", link))
                    self.assertTrue(email_service.send_email_change_verification_email(address, "Test", link))
                    self.assertTrue(email_service.send_alert_email(address, "AAPL", "above", 10, 12))
                self.assertNotIn(address, str(logs.output))
                self.assertNotIn("private-token", str(logs.output))
                factory.assert_called_once_with(timeout=3)
                self.assertEqual(client.post.call_count, 4)
                client.close.assert_not_called()
            finally:
                email_service.close_brevo_client()
            email_service.close_brevo_client()
            client.close.assert_called_once()


class AuthTests(BaseAPITestCase):
    @patch("app.services.auth.send_signup_verification_email", return_value=True)
    @patch("app.services.auth._generate_one_time_token", return_value="signup-verification-token")
    def test_register_creates_unverified_user_sends_signup_verification_email_and_allows_login(
        self,
        _mock_token,
        mock_send_signup_verification_email,
    ):
        response = self.client.post(
            "/auth/register",
            json={
                "email": "auth@example.com",
                "password": TEST_PASSWORD,
                "displayName": "Auth User",
                "acceptedTerms": True,
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["email"], "auth@example.com")
        self.assertEqual(response.json()["primaryAuthProvider"], "password")
        self.assertEqual(response.json()["planName"], "Free")
        self.assertEqual(response.json()["accountStatus"], "Active")
        self.assertIsNone(response.json()["emailVerifiedAt"])
        mock_send_signup_verification_email.assert_called_once_with(
            "auth@example.com",
            "Auth User",
            f"{settings.frontend_base_url.rstrip('/')}/verify-email/signup-verification-token",
        )

        with self.TestingSessionLocal() as db:
            user = db.query(UserDB).filter_by(email="auth@example.com").first()
            self.assertIsNotNone(user)
            self.assertIsNone(user.emailVerifiedAt)
            self.assertIsNotNone(user.signupVerificationTokenHash)
            self.assertIsNotNone(user.signupVerificationTokenExpiresAt)

        login_response = self.client.post(
            "/auth/login",
            data={"username": "auth@example.com", "password": TEST_PASSWORD},
        )
        self.assertEqual(login_response.status_code, 200)
        payload = login_response.json()
        self.assertIn("access_token", payload)
        self.assertEqual(payload["token_type"], "bearer")

    def test_register_rejects_password_without_number(self):
        response = self.client.post(
            "/auth/register",
            json={
                "email": "missing-number@example.com",
                "password": "Password!",
                "displayName": "Missing Number",
                "acceptedTerms": True,
            },
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn(PASSWORD_POLICY_MESSAGE, response.text)

    def test_register_rejects_password_without_special_character(self):
        response = self.client.post(
            "/auth/register",
            json={
                "email": "missing-special@example.com",
                "password": "Password123",
                "displayName": "Missing Special",
                "acceptedTerms": True,
            },
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn(PASSWORD_POLICY_MESSAGE, response.text)

    def test_login_still_accepts_existing_weak_password_hash(self):
        with self.TestingSessionLocal() as db:
            db.add(
                UserDB(
                    userID="legacy-weak-password-user",
                    email="legacy-password@example.com",
                    passwordHash=hash_password("password123"),
                    displayName="Legacy Password",
                    primaryAuthProvider="password",
                    passwordAuthEnabled=True,
                    emailVerifiedAt=datetime.utcnow(),
                    sessionVersion=1,
                    createdAt=datetime.utcnow(),
                )
            )
            db.commit()

        response = self.client.post(
            "/auth/login",
            data={"username": "legacy-password@example.com", "password": "password123"},
        )

        self.assertEqual(response.status_code, 200)

    @patch("app.services.auth.send_signup_verification_email", return_value=False)
    def test_register_succeeds_when_signup_verification_email_delivery_fails(
        self,
        mock_send_signup_verification_email,
    ):
        response = self.client.post(
            "/auth/register",
            json={
                "email": "welcome-failure@example.com",
                "password": TEST_PASSWORD,
                "displayName": "Welcome Failure",
                "acceptedTerms": True,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["email"], "welcome-failure@example.com")
        self.assertIsNone(response.json()["emailVerifiedAt"])
        mock_send_signup_verification_email.assert_called_once()

    def test_authenticated_user_profile_returns_display_name(self):
        token = self.register_and_login(
            email="profile@example.com",
            password=TEST_PASSWORD,
            display_name="Profile User",
        )

        response = self.client.get("/auth/me", headers=self.auth_headers(token))
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertEqual(payload["email"], "profile@example.com")
        self.assertEqual(payload["displayName"], "Profile User")
        self.assertEqual(payload["primaryAuthProvider"], "password")

    @patch("app.api.routes.auth.build_google_authorization_url")
    def test_google_login_redirects_to_google_provider(self, mock_build_google_url):
        mock_build_google_url.return_value = "https://accounts.google.com/o/oauth2/v2/auth?client_id=test"

        response = self.client.get("/auth/google/login", follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        self.assertEqual(
            response.headers["location"],
            "https://accounts.google.com/o/oauth2/v2/auth?client_id=test",
        )
        mock_build_google_url.assert_called_once_with(
            ANY,
            "/",
            intent="login",
            accepted_terms=False,
            frontend_origin=None,
            request_origin="http://testserver",
        )

    @patch("app.services.auth.send_signup_verification_email", return_value=True)
    @patch("app.api.routes.auth.exchange_google_code_for_userinfo", new_callable=AsyncMock)
    def test_google_login_callback_creates_verified_user_and_redirects_with_token(
        self,
        mock_exchange_google_code,
        mock_send_signup_verification_email,
    ):
        mock_exchange_google_code.return_value = (
            {
                "email": "googleuser@example.com",
                "name": "Google User",
                "sub": "google-sub-1",
            },
            {"returnTo": "/", "intent": "login", "acceptedTerms": True},
        )

        response = self.client.get(
            "/auth/google/callback",
            params={"code": "google-code", "state": "signed-state"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 307)
        parsed_redirect = urlparse(response.headers["location"])
        self.assertEqual(
            f"{parsed_redirect.scheme}://{parsed_redirect.netloc}{parsed_redirect.path}",
            f"{settings.frontend_base_url.rstrip('/')}/",
        )
        fragment_params = parse_qs(parsed_redirect.fragment)
        self.assertTrue(fragment_params.get("token"))
        self.assertEqual(
            fragment_params.get("authSuccess"),
            ["Account created and signed in with Google."],
        )
        mock_exchange_google_code.assert_awaited_once_with(
            "google-code",
            "signed-state",
            ANY,
            request_origin="http://testserver",
        )

        with self.TestingSessionLocal() as db:
            user = db.query(UserDB).filter_by(email="googleuser@example.com").first()
            self.assertIsNotNone(user)
            self.assertEqual(user.displayName, "Google User")
            self.assertEqual(user.primaryAuthProvider, "google")
            self.assertFalse(user.passwordAuthEnabled)
            self.assertEqual(user.googleSubject, "google-sub-1")
            self.assertIsNotNone(user.emailVerifiedAt)
            self.assertIsNone(user.signupVerificationTokenHash)
            self.assertIsNone(user.signupVerificationTokenExpiresAt)
            self.assertFalse(user.isAdmin)
            self.assertTrue(user.isActive)
        mock_send_signup_verification_email.assert_not_called()

    @patch("app.services.auth.send_signup_verification_email", return_value=True)
    @patch("app.api.routes.auth.exchange_google_code_for_userinfo", new_callable=AsyncMock)
    def test_google_callback_existing_google_user_does_not_send_signup_verification_email(
        self,
        mock_exchange_google_code,
        mock_send_signup_verification_email,
    ):
        mock_exchange_google_code.return_value = (
            {
                "email": "returning-google@example.com",
                "name": "Returning Google",
                "sub": "google-sub-returning",
            },
            {"returnTo": "/", "intent": "signup", "acceptedTerms": True},
        )

        first_response = self.client.get(
            "/auth/google/callback",
            params={"code": "google-code", "state": "signed-state"},
            follow_redirects=False,
        )
        self.assertEqual(first_response.status_code, 307)
        mock_send_signup_verification_email.assert_not_called()
        mock_send_signup_verification_email.reset_mock()

        with self.TestingSessionLocal() as db:
            first_user = db.query(UserDB).filter_by(email="returning-google@example.com").first()
            self.assertIsNotNone(first_user)
            self.assertIsNotNone(first_user.emailVerifiedAt)

        mock_exchange_google_code.return_value = (
            {
                "email": "returning-google@example.com",
                "name": "Returning Google",
                "sub": "google-sub-returning",
            },
            {"returnTo": "/", "intent": "login", "acceptedTerms": False},
        )

        second_response = self.client.get(
            "/auth/google/callback",
            params={"code": "google-code", "state": "signed-state"},
            follow_redirects=False,
        )

        self.assertEqual(second_response.status_code, 307)
        mock_send_signup_verification_email.assert_not_called()

        with self.TestingSessionLocal() as db:
            returning_user = db.query(UserDB).filter_by(email="returning-google@example.com").first()
            self.assertIsNotNone(returning_user)
            self.assertIsNotNone(returning_user.emailVerifiedAt)

    @patch("app.services.auth.send_signup_verification_email", return_value=True)
    @patch("app.api.routes.auth.exchange_google_code_for_userinfo", new_callable=AsyncMock)
    def test_google_callback_links_existing_password_account_without_weakening_password_rules(
        self,
        mock_exchange_google_code,
        mock_send_signup_verification_email,
    ):
        token = self.register_and_login(email="hybrid@example.com", password=TEST_PASSWORD)
        mock_send_signup_verification_email.reset_mock()
        mock_exchange_google_code.return_value = (
            {
                "email": "hybrid@example.com",
                "name": "Hybrid User",
                "sub": "google-sub-hybrid",
            },
            {"returnTo": "/", "intent": "login", "acceptedTerms": False},
        )

        response = self.client.get(
            "/auth/google/callback",
            params={"code": "google-code", "state": "signed-state"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 307)
        with self.TestingSessionLocal() as db:
            user = db.query(UserDB).filter_by(email="hybrid@example.com").first()
            self.assertIsNotNone(user)
            self.assertEqual(user.primaryAuthProvider, "password")
            self.assertTrue(user.passwordAuthEnabled)
            self.assertEqual(user.googleSubject, "google-sub-hybrid")
            self.assertIsNone(user.emailVerifiedAt)
        mock_send_signup_verification_email.assert_not_called()

        missing_current_password_response = self.client.post(
            "/auth/me/password",
            json={"newPassword": NEW_TEST_PASSWORD},
            headers=self.auth_headers(token),
        )
        self.assertEqual(missing_current_password_response.status_code, 400)
        self.assertIn("current password", missing_current_password_response.text)

        change_response = self.client.post(
            "/auth/me/password",
            json={"currentPassword": TEST_PASSWORD, "newPassword": NEW_TEST_PASSWORD},
            headers=self.auth_headers(token),
        )
        self.assertEqual(change_response.status_code, 200)

    @patch("app.api.routes.auth.exchange_google_code_for_userinfo", new_callable=AsyncMock)
    def test_google_callback_rejects_inactive_google_account(self, mock_exchange_google_code):
        with self.TestingSessionLocal() as db:
            db.add(
                UserDB(
                    userID="inactive-google-user",
                    email="inactive-google@example.com",
                    passwordHash=hash_password(TEST_PASSWORD),
                    displayName="Inactive Google",
                    primaryAuthProvider="google",
                    passwordAuthEnabled=False,
                    googleSubject="inactive-google-subject",
                    emailVerifiedAt=datetime.utcnow(),
                    sessionVersion=1,
                    isAdmin=False,
                    isActive=False,
                    createdAt=datetime.utcnow(),
                ),
            )
            db.commit()

        mock_exchange_google_code.return_value = (
            {
                "email": "inactive-google@example.com",
                "name": "Inactive Google",
                "sub": "inactive-google-subject",
            },
            {"returnTo": "/dashboard", "intent": "login", "acceptedTerms": True},
        )

        response = self.client.get(
            "/auth/google/callback",
            params={"code": "google-code", "state": "signed-state"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 307)
        parsed_redirect = urlparse(response.headers["location"])
        self.assertEqual(parsed_redirect.path, "/login")
        self.assertIn("currently unavailable", parse_qs(parsed_redirect.fragment)["authError"][0])

    @patch("app.api.routes.auth.exchange_google_code_for_userinfo", new_callable=AsyncMock)
    def test_google_callback_requires_terms_before_automatic_creation(
        self,
        mock_exchange_google_code,
    ):
        mock_exchange_google_code.return_value = (
            {
                "email": "no-terms-google@example.com",
                "name": "No Terms",
                "sub": "no-terms-google-subject",
            },
            {"returnTo": "/dashboard", "intent": "login", "acceptedTerms": False},
        )

        response = self.client.get(
            "/auth/google/callback",
            params={"code": "google-code", "state": "signed-state"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 307)
        parsed_redirect = urlparse(response.headers["location"])
        self.assertEqual(parsed_redirect.path, "/login")
        self.assertIn("Terms", parse_qs(parsed_redirect.fragment)["authError"][0])
        with self.TestingSessionLocal() as db:
            self.assertIsNone(db.query(UserDB).filter_by(email="no-terms-google@example.com").first())

    def test_google_oauth_state_can_only_be_consumed_once(self):
        nonce = "single-use-google-oauth-state"
        with self.TestingSessionLocal() as db:
            db.add(
                GoogleOAuthStateDB(
                    nonceHash=hashlib.sha256(nonce.encode("utf-8")).hexdigest(),
                    expiresAt=datetime.utcnow() + timedelta(minutes=5),
                    createdAt=datetime.utcnow(),
                ),
            )
            db.commit()
            consume_google_oauth_state(db, {"nonce": nonce})
            with self.assertRaisesRegex(GoogleAuthError, "already used"):
                consume_google_oauth_state(db, {"nonce": nonce})

    def test_protected_route_requires_valid_token(self):
        token = self.register_and_login()
        response = self.client.get("/alerts/", headers=self.auth_headers(token))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalCount"], 0)

    def test_register_requires_terms_acceptance(self):
        response = self.client.post(
            "/auth/register",
            json={
                "email": "missingterms@example.com",
                "password": TEST_PASSWORD,
                "displayName": "Missing Terms",
                "acceptedTerms": False,
            },
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn("Terms", response.text)

    def test_update_profile_changes_display_name(self):
        token = self.register_and_login(
            email="rename@example.com",
            password=TEST_PASSWORD,
            display_name="Original Name",
        )

        response = self.client.patch(
            "/auth/me",
            json={"displayName": "Updated Name"},
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["displayName"], "Updated Name")
        self.assertEqual(response.json()["email"], "rename@example.com")

    @patch("app.services.auth.send_email_change_verification_email", return_value=True)
    @patch("app.services.auth._generate_one_time_token", return_value="email-change-token")
    def test_email_change_request_stores_pending_email(
        self,
        _mock_token,
        mock_send_email,
    ):
        token = self.register_and_login(email="profilechange@example.com")

        response = self.client.patch(
            "/auth/me",
            json={"email": "newprofile@example.com"},
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["email"], "profilechange@example.com")
        self.assertEqual(payload["pendingEmail"], "newprofile@example.com")
        self.assertIsNone(payload["emailVerifiedAt"])
        mock_send_email.assert_called_once()
        _, _, verification_url = mock_send_email.call_args.args
        self.assertEqual(
            verification_url,
            f"{settings.frontend_base_url.rstrip('/')}/verify-email/email-change-token",
        )

        with self.TestingSessionLocal() as db:
            user = db.query(UserDB).filter_by(email="profilechange@example.com").first()
            self.assertIsNotNone(user)
            self.assertEqual(user.pendingEmail, "newprofile@example.com")
            self.assertIsNotNone(user.pendingEmailTokenHash)
            self.assertIsNotNone(user.pendingEmailTokenExpiresAt)

    @patch("app.services.auth.send_signup_verification_email", return_value=True)
    @patch("app.services.auth._generate_one_time_token", return_value="signup-verify-token")
    def test_verify_email_marks_signup_verified_and_clears_signup_token(
        self,
        _mock_token,
        _mock_send_signup_verification_email,
    ):
        register_response = self.client.post(
            "/auth/register",
            json={
                "email": "verifyme@example.com",
                "password": TEST_PASSWORD,
                "displayName": "Verify Me",
                "acceptedTerms": True,
            },
        )

        self.assertEqual(register_response.status_code, 201)
        self.assertIsNone(register_response.json()["emailVerifiedAt"])

        verify_response = self.client.post(
            "/auth/email/verify",
            json={"token": "signup-verify-token"},
        )

        self.assertEqual(verify_response.status_code, 200)
        self.assertEqual(verify_response.json()["message"], "Email verified successfully.")

        with self.TestingSessionLocal() as db:
            user = db.query(UserDB).filter_by(email="verifyme@example.com").first()
            self.assertIsNotNone(user)
            self.assertEqual(user.email, "verifyme@example.com")
            self.assertIsNotNone(user.emailVerifiedAt)
            self.assertIsNone(user.signupVerificationTokenHash)
            self.assertIsNone(user.signupVerificationTokenExpiresAt)

    @patch("app.services.auth.send_email_change_verification_email", return_value=True)
    @patch(
        "app.services.auth._generate_one_time_token",
        side_effect=["signup-dummy-token", "verify-email-token"],
    )
    def test_verify_email_commits_pending_email(self, _mock_token, _mock_send_email):
        token = self.register_and_login(email="beforeverify@example.com")

        request_response = self.client.patch(
            "/auth/me",
            json={"email": "afterverify@example.com"},
            headers=self.auth_headers(token),
        )
        self.assertEqual(request_response.status_code, 200)

        verify_response = self.client.post(
            "/auth/email/verify",
            json={"token": "verify-email-token"},
        )

        self.assertEqual(verify_response.status_code, 200)
        self.assertEqual(verify_response.json()["message"], "Email verified successfully.")

        old_login_response = self.client.post(
            "/auth/login",
            data={"username": "beforeverify@example.com", "password": TEST_PASSWORD},
        )
        self.assertEqual(old_login_response.status_code, 401)

        new_login_response = self.client.post(
            "/auth/login",
            data={"username": "afterverify@example.com", "password": TEST_PASSWORD},
        )
        self.assertEqual(new_login_response.status_code, 200)

        with self.TestingSessionLocal() as db:
            user = db.query(UserDB).filter_by(email="afterverify@example.com").first()
            self.assertIsNotNone(user)
            self.assertIsNotNone(user.emailVerifiedAt)
            self.assertIsNone(user.signupVerificationTokenHash)
            self.assertIsNone(user.signupVerificationTokenExpiresAt)

    @patch("app.services.auth.send_password_reset_email", return_value=True)
    @patch("app.services.auth._generate_one_time_token", return_value="password-reset-token")
    def test_forgot_password_returns_generic_message_for_known_and_unknown_emails(
        self,
        _mock_token,
        mock_send_email,
    ):
        self.register_and_login(email="recoverable@example.com")

        known_response = self.client.post(
            "/auth/password/forgot",
            json={"email": "recoverable@example.com"},
        )
        unknown_response = self.client.post(
            "/auth/password/forgot",
            json={"email": "unknown@example.com"},
        )

        self.assertEqual(known_response.status_code, 200)
        self.assertEqual(unknown_response.status_code, 200)
        self.assertEqual(known_response.json(), unknown_response.json())
        mock_send_email.assert_called_once()
        _, _, reset_url = mock_send_email.call_args.args
        self.assertEqual(
            reset_url,
            f"{settings.frontend_base_url.rstrip('/')}/reset-password/password-reset-token",
        )

    @patch.dict(os.environ, {"FRONTEND_BASE_URL": "https://marketmetrics.dev\n"}, clear=False)
    @patch("app.services.auth.send_password_reset_email", return_value=True)
    @patch("app.services.auth._generate_one_time_token", return_value="token with/slash")
    def test_forgot_password_sanitizes_and_encodes_reset_url(
        self,
        _mock_token,
        mock_send_email,
    ):
        self.register_and_login(email="newline-base-url@example.com")

        response = self.client.post(
            "/auth/password/forgot",
            json={"email": "newline-base-url@example.com"},
        )

        self.assertEqual(response.status_code, 200)
        mock_send_email.assert_called_once()
        _, _, reset_url = mock_send_email.call_args.args
        self.assertEqual(
            reset_url,
            "https://marketmetrics.dev/reset-password/token%20with%2Fslash",
        )
        self.assertNotIn("\n", reset_url)

    def test_password_reset_email_html_keeps_action_links_continuous(self):
        from app.services.email import _build_password_reset_email_html

        html = _build_password_reset_email_html(
            "Ayo <Admin>",
            "https://marketmetrics.dev\n/reset-password/reset-token",
        )

        expected_href = 'href="https://marketmetrics.dev/reset-password/reset-token"'
        self.assertEqual(html.count(expected_href), 2)
        self.assertNotIn("https://marketmetrics.dev\n/reset-password", html)
        self.assertIn("Ayo &lt;Admin&gt;", html)

    def test_signup_verification_email_html_escapes_display_name_and_links(self):
        from app.services.email import _build_signup_verification_email_html

        html = _build_signup_verification_email_html(
            "Ayo <Admin>",
            "https://marketmetrics.dev\n/verify-email/signup-token",
        )

        self.assertIn("Verify your MarketMetrics account", html)
        self.assertIn("Verify your account", html)
        self.assertIn("Ayo &lt;Admin&gt;", html)
        self.assertNotIn("Ayo <Admin>", html)
        self.assertEqual(html.count('href="https://marketmetrics.dev/verify-email/signup-token"'), 2)
        self.assertNotIn("https://marketmetrics.dev\n/verify-email", html)

    def test_email_action_url_redaction_keeps_tokens_out_of_logs(self):
        from app.services.email import _redact_action_url

        redacted_url = _redact_action_url(
            "https://marketmetrics.dev\n/reset-password/private-reset-token",
        )

        self.assertEqual(redacted_url, "https://marketmetrics.dev/reset-password/<redacted>")
        self.assertNotIn("private-reset-token", redacted_url)
        self.assertNotIn("\n", redacted_url)

    @patch.dict(
        os.environ,
        {
            "BREVO_TRANSACTIONAL_EMAIL_URL": "https://api.brevo.com/v3/smtp/email\n",
            "BREVO_API_KEY": "\tbrevo-key\n",
            "EMAIL_FROM_ADDRESS": "noreply@marketmetrics.dev\n",
        },
        clear=False,
    )
    def test_email_provider_config_strips_hidden_control_whitespace(self):
        self.assertEqual(settings.brevo_transactional_email_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(settings.brevo_api_key, "brevo-key")
        self.assertEqual(settings.email_from_address, "noreply@marketmetrics.dev")

    @patch("app.services.auth.send_password_reset_email", return_value=True)
    @patch("app.services.auth._generate_one_time_token", return_value="live-reset-token")
    def test_password_reset_consumes_token_and_allows_new_login(self, _mock_token, _mock_send_email):
        self.register_and_login(
            email="resetme@example.com",
            password=TEST_PASSWORD,
            display_name="Reset Me",
        )

        forgot_response = self.client.post(
            "/auth/password/forgot",
            json={"email": "resetme@example.com"},
        )
        self.assertEqual(forgot_response.status_code, 200)

        reset_response = self.client.post(
            "/auth/password/reset",
            json={"token": "live-reset-token", "newPassword": NEW_TEST_PASSWORD},
        )
        self.assertEqual(reset_response.status_code, 200)

        reused_response = self.client.post(
            "/auth/password/reset",
            json={"token": "live-reset-token", "newPassword": ANOTHER_TEST_PASSWORD},
        )
        self.assertEqual(reused_response.status_code, 400)

        old_login_response = self.client.post(
            "/auth/login",
            data={"username": "resetme@example.com", "password": TEST_PASSWORD},
        )
        self.assertEqual(old_login_response.status_code, 401)

        new_login_response = self.client.post(
            "/auth/login",
            data={"username": "resetme@example.com", "password": NEW_TEST_PASSWORD},
        )
        self.assertEqual(new_login_response.status_code, 200)

    @patch("app.services.auth.send_password_reset_email", return_value=True)
    @patch("app.services.auth._generate_one_time_token", return_value="weak-reset-token")
    def test_password_reset_rejects_weak_new_password(self, _mock_token, _mock_send_email):
        self.register_and_login(
            email="weakreset@example.com",
            password=TEST_PASSWORD,
            display_name="Weak Reset",
        )

        forgot_response = self.client.post(
            "/auth/password/forgot",
            json={"email": "weakreset@example.com"},
        )
        self.assertEqual(forgot_response.status_code, 200)

        reset_response = self.client.post(
            "/auth/password/reset",
            json={"token": "weak-reset-token", "newPassword": "weakpass"},
        )

        self.assertEqual(reset_response.status_code, 422)
        self.assertIn(PASSWORD_POLICY_MESSAGE, reset_response.text)

    def test_change_password_requires_current_password_and_invalidates_token(self):
        token = self.register_and_login(email="changepw@example.com", password=TEST_PASSWORD)

        missing_current_response = self.client.post(
            "/auth/me/password",
            json={"newPassword": BRAND_NEW_PASSWORD},
            headers=self.auth_headers(token),
        )
        self.assertEqual(missing_current_response.status_code, 400)

        update_response = self.client.post(
            "/auth/me/password",
            json={"currentPassword": TEST_PASSWORD, "newPassword": BRAND_NEW_PASSWORD},
            headers=self.auth_headers(token),
        )
        self.assertEqual(update_response.status_code, 200)

        expired_token_response = self.client.get("/auth/me", headers=self.auth_headers(token))
        self.assertEqual(expired_token_response.status_code, 401)

        new_login_response = self.client.post(
            "/auth/login",
            data={"username": "changepw@example.com", "password": BRAND_NEW_PASSWORD},
        )
        self.assertEqual(new_login_response.status_code, 200)

    def test_change_password_rejects_weak_new_password(self):
        token = self.register_and_login(email="weakchange@example.com", password=TEST_PASSWORD)

        response = self.client.post(
            "/auth/me/password",
            json={"currentPassword": TEST_PASSWORD, "newPassword": "weakpass"},
            headers=self.auth_headers(token),
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn(PASSWORD_POLICY_MESSAGE, response.text)

    def test_logout_all_invalidates_existing_token(self):
        token = self.register_and_login(email="logoutall@example.com")

        logout_response = self.client.post(
            "/auth/me/logout-all",
            headers=self.auth_headers(token),
        )

        self.assertEqual(logout_response.status_code, 200)
        self.assertEqual(logout_response.json()["message"], "Signed out of all sessions.")

        expired_token_response = self.client.get("/auth/me", headers=self.auth_headers(token))
        self.assertEqual(expired_token_response.status_code, 401)

    def test_inactive_account_cannot_login_or_use_existing_token(self):
        token = self.register_and_login(email="inactive-password@example.com")
        with self.TestingSessionLocal() as db:
            user = db.query(UserDB).filter_by(email="inactive-password@example.com").first()
            self.assertIsNotNone(user)
            user.isActive = False
            db.commit()

        login_response = self.client.post(
            "/auth/login",
            data={"username": "inactive-password@example.com", "password": TEST_PASSWORD},
        )
        self.assertEqual(login_response.status_code, 401)

        authenticated_response = self.client.get(
            "/auth/me",
            headers=self.auth_headers(token),
        )
        self.assertEqual(authenticated_response.status_code, 403)
