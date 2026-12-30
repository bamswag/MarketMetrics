import threading
import unittest
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
from anyio import WouldBlock
from sqlalchemy.exc import OperationalError

from app.api.routes import growth_projections as growth_projection_routes
from app.integrations.alpaca.client import AlpacaMarketDataError
from app.orm_models.simulation_history import SimulationHistoryDB
from app.orm_models.user import UserDB
from app.projections.assumptions import (
    build_projection_month_end_dates,
    derive_historical_projection_assumptions,
    resample_to_month_end_closes,
)
from app.projections.engine import build_deterministic_projection_path
from app.projections.monte_carlo import run_monte_carlo_projection
from app.schemas.growth_projections import LongTermProjectionRequest

try:
    from test_auth import BaseAPITestCase, _generate_synthetic_rows
except ModuleNotFoundError:
    from tests.test_auth import BaseAPITestCase, _generate_synthetic_rows


class LongTermProjectionServiceTests(unittest.TestCase):
    def test_resample_and_historical_defaults_are_derived_from_monthly_data(self):
        rows = _generate_synthetic_rows(date(2014, 1, 2), 3200, 100.0, 0.0008)

        monthly_closes = resample_to_month_end_closes(rows)
        assumptions = derive_historical_projection_assumptions(rows)

        self.assertGreaterEqual(len(monthly_closes), 36)
        self.assertIn("expectedAnnualReturn", assumptions)
        self.assertIn("annualVolatility", assumptions)
        self.assertGreater(assumptions["historyWindowYearsUsed"], 3)

    def test_deterministic_projection_applies_monthly_contributions(self):
        projection_dates = build_projection_month_end_dates(date(2026, 1, 15), 12)
        result = build_deterministic_projection_path(
            initial_amount=1000.0,
            projection_dates=projection_dates,
            annual_return=0.0,
            recurring_contribution=100.0,
            contribution_frequency="monthly",
        )

        self.assertEqual(len(result["monthlyValues"]), 12)
        self.assertAlmostEqual(result["projectedEndValue"], 2200.0, places=4)
        self.assertAlmostEqual(result["projectedContributionTotal"], 1200.0, places=4)

    def test_monte_carlo_projection_returns_sorted_percentile_bands(self):
        result = run_monte_carlo_projection(
            initial_amount=1000.0,
            projection_months=24,
            annual_return=0.08,
            annual_volatility=0.15,
            recurring_contribution=50.0,
            contribution_frequency="monthly",
            simulation_runs=250,
        )

        self.assertEqual(len(result["p10Series"]), 24)
        self.assertEqual(len(result["p50Series"]), 24)
        self.assertEqual(len(result["p90Series"]), 24)
        self.assertLessEqual(result["p10EndValue"], result["p50EndValue"])
        self.assertLessEqual(result["p50EndValue"], result["p90EndValue"])
        self.assertGreaterEqual(result["probabilityOfProfit"], 0.0)
        self.assertLessEqual(result["probabilityOfProfit"], 1.0)

    def test_monte_carlo_calculates_all_percentiles_once_per_month(self):
        with patch("numpy.percentile", wraps=np.percentile) as percentile:
            result = run_monte_carlo_projection(
                initial_amount=1000.0,
                projection_months=24,
                annual_return=0.08,
                annual_volatility=0.15,
                recurring_contribution=50.0,
                contribution_frequency="monthly",
                simulation_runs=250,
            )

        self.assertEqual(percentile.call_count, 24)
        self.assertTrue(
            all(tuple(call.args[1]) == (10, 50, 90) for call in percentile.call_args_list)
        )
        self.assertEqual(result["p10EndValue"], result["p10Series"][-1])
        self.assertEqual(result["p50EndValue"], result["p50Series"][-1])
        self.assertEqual(result["p90EndValue"], result["p90Series"][-1])


class LongTermProjectionThreadingTests(unittest.IsolatedAsyncioTestCase):
    @patch("app.projections.engine.fetch_company_name", return_value="Microsoft Corporation")
    @patch("app.projections.engine.fetch_daily_bar_rows", new_callable=AsyncMock)
    async def test_monte_carlo_runs_outside_the_event_loop_thread(
        self,
        mock_fetch_daily_bar_rows,
        _mock_fetch_company_name,
    ):
        from app.projections import engine

        mock_fetch_daily_bar_rows.return_value = _generate_synthetic_rows(
            date(2013, 1, 2),
            3400,
            220.0,
            0.0009,
        )
        request = LongTermProjectionRequest(
            symbol="MSFT",
            years=1,
            initialAmount=1000,
            expectedAnnualReturn=0.08,
            annualVolatility=0.16,
            simulationRuns=25,
        )
        event_loop_thread = threading.get_ident()
        monte_carlo_thread = None
        original = engine.run_monte_carlo_projection

        def record_thread(**kwargs):
            nonlocal monte_carlo_thread
            monte_carlo_thread = threading.get_ident()
            return original(**kwargs)

        with patch.object(engine, "run_monte_carlo_projection", side_effect=record_thread):
            await engine.project_long_term(request)

        self.assertNotEqual(monte_carlo_thread, event_loop_thread)


class LongTermProjectionApiTests(BaseAPITestCase):
    @patch("app.projections.engine.fetch_daily_bar_rows", new_callable=AsyncMock)
    def test_guest_projection_is_temporary_and_account_history_is_isolated(self, bars):
        bars.return_value = self._projection_rows("MSFT")
        body = {"symbol": "MSFT", "years": 5, "initialAmount": 1000, "simulationRuns": 250}
        guest = self.client.post("/project/long-term", json=body)
        self.assertEqual(guest.status_code, 200)
        with self.TestingSessionLocal() as db:
            self.assertEqual(db.query(SimulationHistoryDB).count(), 0)

        first = self.auth_headers(self.register_and_login(email="first@example.com"))
        second = self.auth_headers(self.register_and_login(email="second@example.com"))
        self.assertEqual(self.client.get("/simulate/history", headers=first).json(), [])
        saved = self.client.post("/project/long-term", json=body, headers=first)
        self.assertEqual(saved.status_code, 200)
        history = self.client.get("/simulate/history", headers=first).json()
        self.assertEqual(len(history), 1)
        self.assertEqual(self.client.get("/simulate/history", headers=second).json(), [])
        path = "/simulate/history/" + history[0]["simulationId"]
        self.assertEqual(self.client.patch(path, json={"notes": "test"}, headers=second).status_code, 404)
        self.assertEqual(self.client.delete(path, headers=second).status_code, 404)
        self.assertEqual(self.client.get("/simulate/history", headers=first).json(), history)

    def test_invalid_sessions_and_database_errors_never_run_as_guests(self):
        token = self.register_and_login()
        requests = {
            "/project/long-term": {"symbol": "MSFT", "years": 5, "initialAmount": 1000},
            "/predict/forecast": {"symbol": "MSFT", "horizonDays": 1},
            "/simulate/": {
                "assetSymbol": "MSFT", "initialAmount": 1000,
                "startDate": "2024-01-01", "endDate": "2024-02-01",
            },
        }
        with (
            patch("app.projections.engine.project_long_term", new_callable=AsyncMock) as project,
            patch("app.forecasting.inference.predict_forecast", new_callable=AsyncMock) as forecast,
            patch("app.api.routes.simulations.run_simulation", new_callable=AsyncMock) as simulate,
        ):
            for path, body in requests.items():
                for header in ("", "Basic invalid", "Bearer", "Bearer invalid"):
                    response = self.client.post(path, json=body, headers={"Authorization": header})
                    self.assertEqual(response.status_code, 401)
                with patch(
                    "app.core.auth_dependencies.get_user_by_id",
                    side_effect=OperationalError(None, None, Exception()),
                ):
                    response = self.client.post(path, json=body, headers=self.auth_headers(token))
                    self.assertEqual(response.status_code, 500)
                    self.assertEqual(response.json(), {
                        "detail": "Internal server error. Check backend logs for details."
                    })
            with self.TestingSessionLocal() as db:
                user = db.query(UserDB).one()
                user.isActive = False
                db.commit()
            for path, body in requests.items():
                response = self.client.post(path, json=body, headers=self.auth_headers(token))
                self.assertEqual(response.status_code, 403)
            with self.TestingSessionLocal() as db:
                user = db.query(UserDB).one()
                user.isActive = True
                user.sessionVersion += 1
                db.commit()
            for path, body in requests.items():
                response = self.client.post(path, json=body, headers=self.auth_headers(token))
                self.assertEqual(response.status_code, 401)
            project.assert_not_awaited()
            forecast.assert_not_awaited()
            simulate.assert_not_awaited()

    @staticmethod
    def _projection_rows(symbol: str):
        base = {
            "MSFT": (220.0, 0.0009),
            "AAPL": (150.0, 0.0011),
        }
        start_price, slope = base.get(symbol, (180.0, 0.0008))
        return _generate_synthetic_rows(date(2013, 1, 2), 3400, start_price, slope)

    @patch("app.projections.engine.fetch_company_name")
    @patch("app.projections.engine.fetch_daily_bar_rows", new_callable=AsyncMock)
    def test_long_term_projection_returns_monthly_projection_payload(
        self,
        mock_fetch_daily_bar_rows,
        mock_fetch_company_name,
    ):
        token = self.register_and_login(email="project@example.com")
        mock_fetch_company_name.return_value = "Microsoft Corporation"

        async def side_effect(symbol, start=None, end=None, asset_class=None):
            return self._projection_rows(symbol)

        mock_fetch_daily_bar_rows.side_effect = side_effect

        response = self.client.post(
            "/project/long-term",
            headers=self.auth_headers(token),
            json={
                "symbol": "MSFT",
                "years": 5,
                "initialAmount": 1000,
                "recurringContribution": 200,
                "contributionFrequency": "monthly",
                "expectedAnnualReturn": 0.08,
                "annualVolatility": 0.16,
                "inflationRate": 0.02,
                "simulationRuns": 250,
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["symbol"], "MSFT")
        # companyName must be a real string, not a coroutine repr
        self.assertIsInstance(payload["companyName"], str)
        self.assertNotIn("coroutine", payload["companyName"])
        self.assertEqual(payload["projectionYears"], 5)
        self.assertEqual(payload["projectionMonths"], 60)
        self.assertEqual(len(payload["monthlyChartData"]), 60)
        self.assertEqual(payload["assumptionsUsed"]["source"], "full_override")
        self.assertIn("deterministicScenarios", payload)
        self.assertIn("monteCarloSummary", payload)
        self.assertIn("realEndValues", payload)
        self.assertIn("totalInvested", payload)
        self.assertIn("nominalProfitGain", payload)
        self.assertIn("realProfitGain", payload)
        self.assertAlmostEqual(payload["totalInvested"], 13000.0, places=4)
        self.assertAlmostEqual(
            payload["deterministicScenarios"]["pessimistic"]["annualReturnUsed"],
            0.02,
            places=6,
        )
        self.assertAlmostEqual(
            payload["deterministicScenarios"]["baseline"]["annualReturnUsed"],
            0.08,
            places=6,
        )
        self.assertAlmostEqual(
            payload["deterministicScenarios"]["optimistic"]["annualReturnUsed"],
            0.15,
            places=6,
        )
        self.assertAlmostEqual(
            payload["nominalEndValues"]["baseline"] - payload["totalInvested"],
            payload["nominalProfitGain"]["baseline"],
            places=3,
        )
        self.assertGreater(payload["projectedContributionTotal"], 0)

    @patch("app.projections.engine.fetch_company_name")
    @patch("app.projections.engine.fetch_daily_bar_rows", new_callable=AsyncMock)
    def test_long_term_projection_supports_fifty_year_monthly_output(
        self,
        mock_fetch_daily_bar_rows,
        mock_fetch_company_name,
    ):
        token = self.register_and_login(email="project50@example.com")
        mock_fetch_company_name.return_value = "Apple Inc."

        async def side_effect(symbol, start=None, end=None, asset_class=None):
            return self._projection_rows(symbol)

        mock_fetch_daily_bar_rows.side_effect = side_effect

        response = self.client.post(
            "/project/long-term",
            headers=self.auth_headers(token),
            json={
                "symbol": "AAPL",
                "years": 50,
                "initialAmount": 1000,
                "recurringContribution": 0,
                "simulationRuns": 200,
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["projectionMonths"], 600)
        self.assertEqual(len(payload["monthlyChartData"]), 600)

    @patch("app.projections.engine.fetch_daily_bar_rows", new_callable=AsyncMock)
    def test_long_term_projection_rejects_invalid_ranges_and_missing_history(
        self,
        mock_fetch_daily_bar_rows,
    ):
        token = self.register_and_login(email="project-errors@example.com")

        invalid_years_response = self.client.post(
            "/project/long-term",
            headers=self.auth_headers(token),
            json={
                "symbol": "MSFT",
                "years": 51,
                "initialAmount": 1000,
            },
        )
        self.assertEqual(invalid_years_response.status_code, 400)

        invalid_runs_response = self.client.post(
            "/project/long-term",
            headers=self.auth_headers(token),
            json={
                "symbol": "MSFT",
                "years": 5,
                "initialAmount": 1000,
                "simulationRuns": 10001,
            },
        )
        self.assertEqual(invalid_runs_response.status_code, 400)

        mock_fetch_daily_bar_rows.side_effect = AlpacaMarketDataError(
            "No historical bar data is available for that symbol."
        )
        missing_history_response = self.client.post(
            "/project/long-term",
            headers=self.auth_headers(token),
            json={
                "symbol": "MSFT",
                "years": 5,
                "initialAmount": 1000,
            },
        )
        self.assertEqual(missing_history_response.status_code, 400)

    def test_long_term_projection_returns_429_when_capacity_is_busy(self):
        token = self.register_and_login(email="project-busy@example.com")
        limiter = MagicMock()
        limiter.acquire_nowait.side_effect = WouldBlock

        with (
            patch.object(
                growth_projection_routes,
                "_projection_capacity",
                limiter,
            ),
            patch(
                "app.projections.engine.project_long_term",
                new_callable=AsyncMock,
                side_effect=ValueError("projection should not start"),
            ) as project,
        ):
            response = self.client.post(
                "/project/long-term",
                headers=self.auth_headers(token),
                json={
                    "symbol": "MSFT",
                    "years": 5,
                    "initialAmount": 1000,
                },
            )

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "2")
        project.assert_not_awaited()
        limiter.release.assert_not_called()

    def test_long_term_projection_releases_capacity_after_failure(self):
        token = self.register_and_login(email="project-release@example.com")
        limiter = MagicMock()

        with (
            patch.object(
                growth_projection_routes,
                "_projection_capacity",
                limiter,
            ),
            patch(
                "app.projections.engine.project_long_term",
                new_callable=AsyncMock,
                side_effect=ValueError("invalid projection"),
            ),
        ):
            response = self.client.post(
                "/project/long-term",
                headers=self.auth_headers(token),
                json={
                    "symbol": "MSFT",
                    "years": 5,
                    "initialAmount": 1000,
                },
            )

        self.assertEqual(response.status_code, 400)
        limiter.acquire_nowait.assert_called_once_with()
        limiter.release.assert_called_once_with()
