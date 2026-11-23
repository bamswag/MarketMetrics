import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.integrations.alpaca import market_data
from app.main import app
from scripts import sync_symbol_catalog, train_stock_model


def _response(payload):
    response = MagicMock()
    response.status_code = 200
    response.text = ""
    response.json.return_value = payload
    return response


class AlpacaClientLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original_client = getattr(market_data, "_http_client", None)
        market_data._http_client = None

    async def asyncTearDown(self):
        client = getattr(market_data, "_http_client", None)
        if client is not None and not client.is_closed:
            await client.aclose()
        market_data._http_client = self.original_client

    async def test_started_client_is_reused_and_closed_once(self):
        start = getattr(market_data, "start_alpaca_http_client", None)
        close = getattr(market_data, "close_alpaca_http_client", None)
        self.assertIsNotNone(start)
        self.assertIsNotNone(close)

        client = MagicMock()
        client.is_closed = False
        client.get = AsyncMock(return_value=_response({"bars": []}))
        client.aclose = AsyncMock()

        with (
            patch.object(market_data.httpx, "AsyncClient", return_value=client) as factory,
            patch.object(
                market_data,
                "_require_credentials",
                return_value={"APCA-API-KEY-ID": "key", "APCA-API-SECRET-KEY": "secret"},
            ),
        ):
            await start()
            await start()
            await market_data._request_json(
                base_url="https://data.alpaca.markets",
                path="/v2/stocks/AAPL/bars",
            )
            await market_data._request_json(
                base_url="https://paper-api.alpaca.markets",
                path="/v2/calendar",
                timeout=7.5,
            )
            await close()
            await close()

        factory.assert_called_once_with()
        self.assertEqual(client.get.await_count, 2)
        first_call, second_call = client.get.await_args_list
        self.assertEqual(first_call.args[0], "https://data.alpaca.markets/v2/stocks/AAPL/bars")
        self.assertEqual(second_call.args[0], "https://paper-api.alpaca.markets/v2/calendar")
        self.assertEqual(second_call.kwargs["timeout"], 7.5)
        self.assertEqual(first_call.kwargs["headers"]["APCA-API-KEY-ID"], "key")
        client.aclose.assert_awaited_once_with()
        self.assertIsNone(market_data._http_client)

    async def test_direct_call_without_lifecycle_uses_temporary_client(self):
        client = MagicMock()
        client.get = AsyncMock(return_value=_response({"bars": []}))
        temporary = MagicMock()
        temporary.__aenter__ = AsyncMock(return_value=client)
        temporary.__aexit__ = AsyncMock(return_value=None)

        with (
            patch.object(market_data.httpx, "AsyncClient", return_value=temporary),
            patch.object(market_data, "_require_credentials", return_value={"token": "value"}),
        ):
            await market_data._request_json(
                base_url="https://data.alpaca.markets/",
                path="/v2/test",
            )

        client.get.assert_awaited_once_with(
            "https://data.alpaca.markets/v2/test",
            params=None,
            headers={"token": "value"},
            timeout=20.0,
        )
        temporary.__aenter__.assert_awaited_once_with()
        temporary.__aexit__.assert_awaited_once()


class AlpacaApplicationLifecycleTests(unittest.TestCase):
    def test_fastapi_starts_and_closes_alpaca_client(self):
        with (
            patch.object(
                market_data,
                "start_alpaca_http_client",
                new_callable=AsyncMock,
                create=True,
            ) as start,
            patch.object(
                market_data,
                "close_alpaca_http_client",
                new_callable=AsyncMock,
                create=True,
            ) as close,
        ):
            with TestClient(app):
                start.assert_awaited_once_with()

        close.assert_awaited_once_with()


class AlpacaScriptLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_catalog_sync_closes_client_after_failure(self):
        with (
            patch.object(
                sync_symbol_catalog,
                "start_alpaca_http_client",
                new_callable=AsyncMock,
                create=True,
            ) as start,
            patch.object(
                sync_symbol_catalog,
                "close_alpaca_http_client",
                new_callable=AsyncMock,
                create=True,
            ) as close,
            patch.object(
                sync_symbol_catalog,
                "fetch_assets_catalog",
                new_callable=AsyncMock,
                side_effect=RuntimeError("provider failed"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "provider failed"):
                await sync_symbol_catalog.main()

        start.assert_awaited_once_with()
        close.assert_awaited_once_with()

    async def test_training_closes_client_after_failure(self):
        args = MagicMock(symbols=None, version=None, lookback_days=None)
        with (
            patch.object(train_stock_model, "parse_args", return_value=args),
            patch.object(
                train_stock_model,
                "start_alpaca_http_client",
                new_callable=AsyncMock,
                create=True,
            ) as start,
            patch.object(
                train_stock_model,
                "close_alpaca_http_client",
                new_callable=AsyncMock,
                create=True,
            ) as close,
            patch.object(
                train_stock_model,
                "train_random_forest_forecaster",
                new_callable=AsyncMock,
                side_effect=RuntimeError("training failed"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "training failed"):
                await train_stock_model.main()

        start.assert_awaited_once_with()
        close.assert_awaited_once_with()


if __name__ == "__main__":
    unittest.main()
