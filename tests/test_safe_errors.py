import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from uvicorn.logging import AccessFormatter

from app.api.routes import websocket_quotes
from app.core.errors import INTERNAL_ERROR, MARKET_UNAVAILABLE
from app.forecasting.training import PredictionModelError
from app.integrations.alpaca import market_data
from app.main import app
from app.services.auth import GoogleAuthError
from app.services.watchlists import get_quote_for_watchlist_item
from app.projections.engine import LongTermProjectionError

MARKER = "private-fixture@example.test /private/path token=EXAMPLE_MARKER"


class SafeHTTPTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_movers_provider_and_server_failures(self):
        for route, name in (("/movers/", "get_market_movers"), ("/movers/featured", "get_featured_mover")):
            for error, status, message in (
                (market_data.AlpacaMarketDataError(MARKER), 502, MARKET_UNAVAILABLE),
                (RuntimeError(MARKER), 500, INTERNAL_ERROR),
            ):
                with patch(f"app.api.routes.movers.{name}", side_effect=error):
                    response = self.client.get(route)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), {"detail": message})

    def test_unhandled_and_framework_errors(self):
        for error, status in (
            (RuntimeError(MARKER), 500),
            (HTTPException(400, detail=MARKER, headers={"X-Error": MARKER}), 400),
        ):
            with patch("app.api.routes.instruments.get_instrument_detail", side_effect=error):
                response = self.client.get("/instruments/EXAMPLE_MARKER")
            self.assertEqual(response.status_code, status)
            self.assertNotIn("EXAMPLE_MARKER", response.text)
            self.assertNotIn("X-Error", response.headers)

    def test_calculation_errors_preserve_status_and_do_not_echo_inputs(self):
        cases = (
            ("/predict/forecast", {"symbol": "AAPL", "horizonDays": 5},
             "app.forecasting.inference.predict_forecast", PredictionModelError("artifacts are missing " + MARKER), 503),
            ("/project/long-term", {"symbol": "AAPL", "years": 5, "initialAmount": 100},
             "app.projections.engine.project_long_term", LongTermProjectionError(MARKER), 400),
            ("/simulate/", {"assetSymbol": "AAPL", "initialAmount": 100,
                            "startDate": "2024-01-01", "endDate": "2024-02-01"},
             "app.services.simulations.fetch_daily_close_series", RuntimeError(MARKER), 502),
        )
        for path, payload, target, error, status in cases:
            with self.subTest(path=path), patch(target, side_effect=error):
                response = self.client.post(path, json=payload)
                self.assertEqual(response.status_code, status)
                self.assertNotIn("EXAMPLE_MARKER", response.text)

    def test_validation_and_redirect(self):
        response = self.client.post("/auth/register", json={
            "password": "EXAMPLE_MARKER", "email": MARKER, "acceptedTerms": False,
        })
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("EXAMPLE_MARKER", response.text)
        self.assertIn("Terms", response.text)
        self.assertIn("password", response.text)
        with patch("app.api.routes.auth.exchange_google_code_for_userinfo", side_effect=GoogleAuthError(MARKER)):
            response = self.client.get("/auth/google/callback?code=fixture&state=fixture", follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        self.assertNotIn("EXAMPLE_MARKER", response.headers["location"])

    def test_server_logs(self):
        # Alembic's logging setup in the migration tests disables existing loggers.
        with (
            patch.object(logging.getLogger("uvicorn.access"), "disabled", False),
            self.assertLogs("uvicorn.access") as logs,
        ):
            logging.getLogger("uvicorn.access").info(
                '%s - "%s %s HTTP/%s" %d', MARKER, "GET", MARKER, "1.1", 500
            )
        formatter = AccessFormatter("%(request_line)s %(status_code)s", use_colors=False)
        line = formatter.format(logs.records[0])
        self.assertIn("500", line)
        self.assertNotIn(MARKER, line)
        for name in ("httpx", "uvicorn.error"):
            with patch.object(logging.getLogger(name), "disabled", False), self.assertLogs(name) as logs:
                logging.getLogger(name).error("Error %s", MARKER, exc_info=RuntimeError(MARKER))
            self.assertNotIn(MARKER, str(logs.output))


class SafeServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_provider_body_and_watchlist_fallback(self):
        client = AsyncMock()
        client.is_closed = False
        for status in (200, 502):
            client.get.return_value = httpx.Response(status, json={"message": MARKER})
            with patch.object(market_data, "_http_client", client), patch.object(
                market_data, "_require_credentials", return_value={}
            ):
                with self.assertRaises(market_data.AlpacaMarketDataError) as error:
                    await market_data._request_json(base_url="https://example.test", path="/fixture")
                self.assertNotIn(MARKER, str(error.exception))
        client.get.side_effect = httpx.ConnectError(MARKER)
        with patch.object(market_data, "_http_client", client), patch.object(
            market_data, "_require_credentials", return_value={}
        ):
            with self.assertRaises(httpx.RequestError) as error:
                await market_data._request_json(base_url="https://example.test", path="/fixture")
            self.assertEqual(str(error.exception), MARKET_UNAVAILABLE)
        with patch("app.services.watchlists.get_quote_cached", side_effect=RuntimeError(MARKER)):
            quote = await get_quote_for_watchlist_item("AAPL")
        self.assertEqual(quote.unavailableReason, MARKET_UNAVAILABLE)

    async def test_quote_backoff_and_close(self):
        for error, code, delays in (
            (RuntimeError(MARKER), 1013, [5, 15, 30]),
            (market_data.AlpacaMarketDataError("No quote data " + MARKER), 1011, []),
        ):
            socket = AsyncMock()
            socket.headers = {}
            with (
                patch.object(websocket_quotes, "get_user_from_ws", return_value=SimpleNamespace(userID=MARKER)),
                patch.object(websocket_quotes, "get_quote_cached", side_effect=error),
                patch.object(websocket_quotes.asyncio, "sleep", new_callable=AsyncMock) as sleep,
                patch.object(websocket_quotes.logger, "disabled", False),
                self.assertLogs(websocket_quotes.logger) as logs,
            ):
                await websocket_quotes.ws_quotes(socket, "EXAMPLE_MARKER")
            messages = [call.args[0] for call in socket.send_json.await_args_list]
            self.assertEqual([m["retryInSeconds"] for m in messages if "retryInSeconds" in m], delays)
            self.assertEqual([call.args[0] for call in sleep.await_args_list], delays[:-1])
            self.assertEqual(socket.close.await_args.kwargs["code"], code)
            self.assertNotIn("EXAMPLE_MARKER", str((messages, logs.output, socket.close.await_args)))

    async def test_quote_recovery_resets_attempt_counter(self):
        socket = AsyncMock()
        socket.headers = {}
        errors = [
            RuntimeError(MARKER), {"price": 1.0}, RuntimeError(MARKER),
            market_data.AlpacaMarketDataError("Missing ALPACA_API_KEY " + MARKER),
        ]
        with (
            patch.object(websocket_quotes, "get_user_from_ws", return_value=SimpleNamespace(userID="fixture")),
            patch.object(websocket_quotes, "get_quote_cached", side_effect=errors),
            patch.object(websocket_quotes, "_evaluate_alerts_sync", return_value=([], None, False)),
            patch.object(websocket_quotes.asyncio, "sleep", new_callable=AsyncMock),
        ):
            await websocket_quotes.ws_quotes(socket, "AAPL")
        messages = [call.args[0] for call in socket.send_json.await_args_list]
        self.assertEqual([m["type"] for m in messages], ["error", "quote", "error", "error"])
        self.assertEqual([m.get("attempt") for m in messages], [1, None, 1, None])
        self.assertEqual(socket.close.await_args.kwargs["code"], 1011)
        self.assertNotIn("EXAMPLE_MARKER", str((messages, socket.close.await_args)))
