from datetime import datetime
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError

from app.core.auth import hash_password
from app.orm_models.price_alert import PriceAlertDB
from app.orm_models.user import UserDB
from app.orm_models.watchlist_item import WatchlistItemDB
from app.schemas.alerts import PriceAlertCreate
from app.services.alerts import create_alert, update_alert
from app.services.auth import register_user
from app.services.watchlists import add_watchlist_item

try:
    from test_auth import BaseAPITestCase, TEST_PASSWORD
except ModuleNotFoundError:
    from tests.test_auth import BaseAPITestCase, TEST_PASSWORD


class ConcurrentCreateTests(BaseAPITestCase):
    def _user(self, user_id: str, email: str) -> UserDB:
        return UserDB(
            userID=user_id,
            email=email,
            passwordHash=hash_password(TEST_PASSWORD),
            displayName=user_id,
            createdAt=datetime.utcnow(),
        )

    def test_registration_loser_rolls_back_and_sends_no_email(self):
        email = "registration-race@example.com"

        with self.TestingSessionLocal() as losing_session:
            original_commit = losing_session.commit

            def commit_after_winner():
                with self.TestingSessionLocal() as winning_session:
                    winning_session.add(self._user("winning-user", email))
                    winning_session.commit()
                original_commit()

            with (
                patch.object(losing_session, "commit", side_effect=commit_after_winner),
                patch("app.services.auth.send_signup_verification_email") as send_email,
            ):
                with self.assertRaisesRegex(ValueError, "Email already registered"):
                    register_user(losing_session, email, TEST_PASSWORD, "Losing request")

            send_email.assert_not_called()
            self.assertEqual(losing_session.query(UserDB).count(), 1)

    def test_watchlist_loser_rolls_back_to_existing_duplicate_response(self):
        with self.TestingSessionLocal() as setup_session:
            setup_session.add(self._user("watchlist-user", "watchlist-race@example.com"))
            setup_session.commit()

        with self.TestingSessionLocal() as losing_session:
            original_commit = losing_session.commit

            def commit_after_winner():
                with self.TestingSessionLocal() as winning_session:
                    winning_session.add(WatchlistItemDB(userID="watchlist-user", symbol="AAPL"))
                    winning_session.commit()
                original_commit()

            with patch.object(losing_session, "commit", side_effect=commit_after_winner):
                with self.assertRaisesRegex(ValueError, "Symbol already exists in watchlist"):
                    add_watchlist_item(losing_session, "watchlist-user", "aapl")

            self.assertEqual(losing_session.query(WatchlistItemDB).count(), 1)

    def test_alert_create_loser_rolls_back_for_every_duplicate_identity(self):
        payloads = (
            PriceAlertCreate(symbol="AAPL", condition="above", targetPrice=200),
            PriceAlertCreate(symbol="AAPL", condition="below", targetPrice=100),
            PriceAlertCreate(
                symbol="BTC/USD",
                condition="percent_change",
                targetPrice=5,
                referencePrice=80000,
            ),
            PriceAlertCreate(
                symbol="BTC/USD",
                condition="range_exit",
                lowerBound=70000,
                upperBound=90000,
            ),
        )

        for index, payload in enumerate(payloads):
            with self.subTest(condition=payload.condition.value):
                with self.TestingSessionLocal() as setup_session:
                    if setup_session.get(UserDB, "alert-user") is None:
                        setup_session.add(self._user("alert-user", "alert-race@example.com"))
                        setup_session.commit()

                with self.TestingSessionLocal() as losing_session:
                    original_commit = losing_session.commit

                    def commit_after_winner():
                        with self.TestingSessionLocal() as winning_session:
                            winning_session.add(
                                PriceAlertDB(
                                    id=f"winner-{index}",
                                    userID="alert-user",
                                    symbol=payload.symbol,
                                    condition=payload.condition.value,
                                    targetPrice=payload.targetPrice,
                                    referencePrice=payload.referencePrice,
                                    lowerBound=payload.lowerBound,
                                    upperBound=payload.upperBound,
                                )
                            )
                            winning_session.commit()
                        original_commit()

                    with patch.object(losing_session, "commit", side_effect=commit_after_winner):
                        with self.assertRaisesRegex(ValueError, "already have an alert"):
                            create_alert(losing_session, "alert-user", payload)

                    self.assertEqual(
                        losing_session.query(PriceAlertDB)
                        .filter(PriceAlertDB.condition == payload.condition.value)
                        .count(),
                        1,
                    )

    def test_alert_update_loser_rolls_back_to_existing_duplicate_response(self):
        with self.TestingSessionLocal() as setup_session:
            setup_session.add(self._user("update-user", "alert-update-race@example.com"))
            setup_session.add_all(
                [
                    PriceAlertDB(
                        id="update-winner",
                        userID="update-user",
                        symbol="AAPL",
                        condition="above",
                        targetPrice=100,
                    ),
                    PriceAlertDB(
                        id="update-loser",
                        userID="update-user",
                        symbol="AAPL",
                        condition="above",
                        targetPrice=200,
                    ),
                ]
            )
            setup_session.commit()

        with self.TestingSessionLocal() as losing_session:
            original_commit = losing_session.commit

            def commit_after_winner():
                with self.TestingSessionLocal() as winning_session:
                    winner = winning_session.get(PriceAlertDB, "update-winner")
                    winner.targetPrice = 300
                    winning_session.commit()
                original_commit()

            with patch.object(losing_session, "commit", side_effect=commit_after_winner):
                with self.assertRaisesRegex(ValueError, "already have an alert"):
                    update_alert(
                        losing_session,
                        "update-user",
                        "update-loser",
                        is_active=None,
                        reset_triggered=False,
                        target_price=300,
                    )

            losing_session.expire_all()
            self.assertEqual(
                losing_session.get(PriceAlertDB, "update-loser").targetPrice,
                200,
            )


if __name__ == "__main__":
    import unittest

    unittest.main()
