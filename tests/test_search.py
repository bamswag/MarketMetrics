import asyncio
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import app.services.search as search_service
from app.integrations.alpaca import market_data
from app.schemas.instruments import ChartReadinessMetadata, InstrumentRange
from app.services import chart_readiness
from app.services.search import (
    DEFAULT_MOVER_UNIVERSE_BY_CATEGORY,
    get_dynamic_mover_universe_symbols_by_category,
    get_symbol_asset_class,
    get_symbol_metadata,
    resolve_company_name,
    resolve_crypto_pair_name,
)

try:
    from test_auth import BaseAPITestCase
except ModuleNotFoundError:
    from tests.test_auth import BaseAPITestCase


class ExactSearchTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        chart_readiness._readiness_cache.clear()
        self.addCleanup(chart_readiness._readiness_cache.clear)
        self.catalog = [
            {"symbol": "AAPL", "name": "Apple Inc."},
            {"symbol": "XPL", "name": "Fixture XPL"},
            {"symbol": "BTC/USD", "name": "Bitcoin", "asset_class": "crypto"},
            {"symbol": "MSFT", "name": "Microsoft"},
            {"symbol": "INACTIVE", "name": "Inactive", "tradable": False},
        ]
        self.metadata = {item["symbol"]: item for item in self.catalog}
        for target, value in (
            ("app.services.search.load_symbol_catalog", lambda: self.catalog),
            ("app.services.search.get_symbol_metadata", self.metadata.get),
            ("app.services.chart_readiness.get_symbol_metadata", self.metadata.get),
        ):
            mock = patch(target, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.bars = [
            {"t": (date.today() - timedelta(days=day)).isoformat() + "T00:00:00Z", "c": 100 + day}
            for day in range(40, -1, -1)
        ]
        provider = patch.object(market_data, "_request_json")
        self.request = provider.start()
        self.addCleanup(provider.stop)

    def search(self, query):
        response = self.client.get("/search/companies", params={"q": query})
        self.assertEqual(response.status_code, 200)
        return response.json()["results"]

    def test_omitted_leading_match_is_verified_in_same_search(self):
        for query, symbol in (
            (" AAPL ", "AAPL"), ("apple", "AAPL"), ("Apple Inc.", "AAPL"),
            ("MSFT", "MSFT"), ("BTC", "BTC/USD"), ("BTC/USD", "BTC/USD"),
        ):
            with self.subTest(query=query):
                chart_readiness._readiness_cache.clear()
                self.request.reset_mock()
                batch = {"XPL": self.bars} if query.strip() == "AAPL" else {}
                single = {symbol: self.bars} if symbol == "BTC/USD" else self.bars
                self.request.side_effect = [{"bars": batch}, {"bars": single}]
                results = self.search(query)
                self.assertEqual([row["symbol"] for row in results], [symbol, *batch])
                self.assertEqual(results[0]["historyPointCount"], len(self.bars))
                self.assertTrue(results[0]["chartReady"])
                self.assertEqual(results[0]["matchScore"], 0.86 if query.lower().startswith("apple") else 1.0)
                self.assertEqual(self.search(query), results)
                self.assertEqual(self.request.await_count, 2)
                first, second = (call.kwargs for call in self.request.await_args_list)
                self.assertEqual(first["params"]["start"], second["params"]["start"])
                self.assertEqual(first["params"]["end"], second["params"]["end"])
                if symbol == "BTC/USD":
                    self.assertEqual(second["params"]["symbols"], symbol)
                else:
                    self.assertEqual(second["path"], f"/v2/stocks/{symbol}/bars")

    def test_ineligible_or_fuzzy_results_do_not_trigger_extra_requests(self):
        for query, bars in (
            ("AAPL", {"AAPL": []}),
            ("AAPL", {"AAPL": self.bars[:4]}),
            ("AAPL", {"AAPL": [{**bar, "c": 100} for bar in self.bars]}),
            ("APPLLE", {}),
        ):
            with self.subTest(query=query, bars=len(bars)):
                chart_readiness._readiness_cache.clear()
                self.request.reset_mock()
                self.request.return_value = {"bars": bars}
                self.assertEqual(self.search(query), [])
                self.request.assert_awaited_once()
        self.request.reset_mock()
        self.assertEqual(self.search("INACTIVE"), [])
        self.request.assert_not_awaited()

    def test_failed_verification_keeps_other_results_and_retries_next_search(self):
        self.request.side_effect = [
            {"bars": {"XPL": self.bars}},
            market_data.AlpacaMarketDataError("Unavailable"),
            {"bars": {"AAPL": self.bars}},
        ]
        self.assertEqual([row["symbol"] for row in self.search("AAPL")], ["XPL"])
        self.assertEqual([row["symbol"] for row in self.search("AAPL")], ["AAPL", "XPL"])
        self.assertEqual(self.request.await_args.kwargs["params"]["symbols"], "AAPL")
        self.assertEqual(self.request.await_count, 3)

    def test_single_symbol_check_still_requires_usable_history(self):
        self.request.side_effect = [{"bars": {"XPL": self.bars}}, {"bars": self.bars[:4]}]
        self.assertEqual([row["symbol"] for row in self.search("AAPL")], ["XPL"])
        self.assertEqual([row["symbol"] for row in self.search("AAPL")], ["XPL"])
        self.assertEqual(self.request.await_count, 2)

    def test_timeout_keeps_verified_results_and_leaves_missing_symbol_retryable(self):
        self.request.side_effect = [{"bars": {"XPL": self.bars}}, {"bars": {"AAPL": self.bars}}]
        with patch.object(chart_readiness, "MISSING_HISTORY_TIMEOUT_SECONDS", 0):
            self.assertEqual([row["symbol"] for row in self.search("AAPL")], ["XPL"])
        self.assertEqual([row["symbol"] for row in self.search("AAPL")], ["AAPL", "XPL"])

    def test_complete_batch_keeps_order_and_response_limit(self):
        self.catalog.extend({"symbol": f"AAPL{i:02}", "name": "Fixture"} for i in range(80))
        self.metadata.update({item["symbol"]: item for item in self.catalog})
        self.request.return_value = {"bars": {item["symbol"]: self.bars for item in self.catalog}}
        results = self.search("AAPL")
        self.assertEqual(len(results), 50)
        self.assertEqual(results[0]["symbol"], "AAPL")
        self.assertEqual([row["symbol"] for row in results[1:]], [f"AAPL{i:02}" for i in range(79, 30, -1)])
        self.assertEqual(self.request.await_count, 2)
        self.assertEqual(sum(len(call.kwargs["params"]["symbols"].split(",")) for call in self.request.await_args_list), 75)


class SearchRouteTests(BaseAPITestCase):
    @patch("app.api.routes.search.get_chart_readiness_batch", new_callable=AsyncMock)
    @patch("app.api.routes.search.search_symbol_catalog")
    def test_company_search_is_available_without_authentication(
        self,
        mock_search_symbol_catalog,
        mock_get_chart_readiness_batch,
    ):
        mock_search_symbol_catalog.return_value = [
            {
                "symbol": "AAPL",
                "name": "Apple Inc.",
                "exchange": "NASDAQ",
                "asset_class": "us_equity",
                "status": "active",
                "tradable": True,
            }
        ]
        mock_get_chart_readiness_batch.return_value = {
            "AAPL": ChartReadinessMetadata(
                chartReady=True,
                availableRanges=[InstrumentRange.six_months, InstrumentRange.max_range],
                defaultRange=InstrumentRange.six_months,
                historyPointCount=92,
                historyStart="2026-04-13",
                historyEnd="2026-10-12",
            )
        }

        response = self.client.get("/search/companies?q=apple")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["query"], "apple")
        self.assertEqual(len(payload["results"]), 1)
        self.assertEqual(payload["results"][0]["symbol"], "AAPL")
        self.assertEqual(payload["results"][0]["assetCategory"], "stocks")

    @patch("app.api.routes.search.get_chart_readiness_batch", new_callable=AsyncMock)
    @patch("app.api.routes.search.search_symbol_catalog")
    def test_company_search_excludes_instruments_without_usable_history(
        self,
        mock_search_symbol_catalog,
        mock_get_chart_readiness_batch,
    ):
        mock_search_symbol_catalog.return_value = [
            {"symbol": "READY", "name": "Ready Inc.", "tradable": True},
            {"symbol": "EMPTY", "name": "Empty Inc.", "tradable": True},
        ]
        mock_get_chart_readiness_batch.return_value = {
            "READY": ChartReadinessMetadata(
                chartReady=True,
                availableRanges=[InstrumentRange.one_month, InstrumentRange.max_range],
                defaultRange=InstrumentRange.one_month,
                historyPointCount=22,
            ),
            "EMPTY": ChartReadinessMetadata(
                chartReady=False,
                unavailableReason="Not enough historical prices are available yet.",
            ),
        }

        response = self.client.get("/search/companies?q=inc")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["symbol"] for item in response.json()["results"]], ["READY"])


class SearchServiceTests(unittest.TestCase):
    def test_bounded_distance_matches_full_distance(self):
        from itertools import product

        words = ["".join(chars) for size in range(6) for chars in product("ab", repeat=size)]
        for left, right in product(words, repeat=2):
            distance = search_service._levenshtein(left, right, max_distance=5)
            for cutoff in (1, 2):
                self.assertEqual(
                    search_service._levenshtein(left, right, max_distance=cutoff),
                    min(distance, cutoff + 1),
                )

    def test_fuzzy_scores_and_order(self):
        catalog = [
            {"symbol": "ABC", "name": "Apple Inc."},
            {"symbol": "XYZ", "name": "Apple ETF"},
            {"symbol": "BTC/USD", "name": "Bitcoin", "asset_class": "crypto"},
            {"symbol": "ZZZ", "name": "Microsift, Microsoft"},
            {"symbol": "OFF", "name": "Apple", "status": "inactive"},
            {"symbol": "BAN", "name": "Apple", "tradable": False},
        ]
        cases = {
            "  APPLe ": [("XYZ", 0.86), ("ABC", 0.86)],
            "applle": [("XYZ", 0.52), ("ABC", 0.52)],
            "BTC": [("BTC/USD", 1.0)],
            "btcusd": [("BTC/USD", 0.68)],
            "bitcon": [("BTC/USD", 0.52)],
            "microsfot": [("ZZZ", 0.47)],
            "microsft": [("ZZZ", 0.52)],
            "a": [("ABC", 0.96), ("XYZ", 0.86)],
            "unmatched long query": [],
        }
        with patch.object(search_service, "load_symbol_catalog", return_value=catalog):
            for query, expected in cases.items():
                with self.subTest(query=query):
                    results = search_service.search_symbol_catalog(query)
                    self.assertEqual([(r["symbol"], r["matchScore"]) for r in results], expected)

    def test_crypto_alias_lookup_resolves_to_catalog_symbol(self):
        metadata = get_symbol_metadata("BTCUSD")

        self.assertIsNotNone(metadata)
        self.assertEqual(metadata["symbol"], "BTC/USD")
        self.assertEqual(get_symbol_asset_class("BTCUSD"), "crypto")

    def test_crypto_pair_name_fallback_handles_live_pairs_missing_from_catalog(self):
        self.assertEqual(resolve_crypto_pair_name("PAXG/USD"), "PAX Gold / US Dollar")
        self.assertEqual(resolve_crypto_pair_name("PEPEUSD"), "Pepe / US Dollar")
        self.assertEqual(resolve_company_name("BCH/USD"), "Bitcoin Cash / US Dollar")

    @patch("app.services.search.fetch_assets_catalog", new_callable=AsyncMock)
    def test_dynamic_mover_universe_uses_active_tradable_usd_crypto_assets(
        self,
        mock_fetch_assets_catalog,
    ):
        mock_fetch_assets_catalog.return_value = [
            {
                "symbol": "BTCUSD",
                "name": "Bitcoin",
                "exchange": "CRYPTO",
                "status": "active",
                "tradable": True,
                "class": "crypto",
            },
            {
                "symbol": "ETH/USD",
                "name": "Ethereum",
                "exchange": "CRYPTO",
                "status": "active",
                "tradable": True,
                "class": "crypto",
            },
            {
                "symbol": "DOGEUSD",
                "name": "Dogecoin",
                "exchange": "CRYPTO",
                "status": "inactive",
                "tradable": True,
                "class": "crypto",
            },
            {
                "symbol": "XRP/BTC",
                "name": "XRP / Bitcoin",
                "exchange": "CRYPTO",
                "status": "active",
                "tradable": True,
                "class": "crypto",
            },
            {
                "symbol": "AVAXUSD",
                "name": "Avalanche",
                "exchange": "CRYPTO",
                "status": "active",
                "tradable": False,
                "class": "crypto",
            },
            {
                "symbol": "AAPL",
                "name": "Apple Inc.",
                "exchange": "NASDAQ",
                "status": "active",
                "tradable": True,
                "class": "us_equity",
            },
        ]

        payload = asyncio.run(
            get_dynamic_mover_universe_symbols_by_category(force_refresh=True)
        )

        self.assertEqual(payload["stocks"], DEFAULT_MOVER_UNIVERSE_BY_CATEGORY["stocks"])
        self.assertEqual(payload["etfs"], DEFAULT_MOVER_UNIVERSE_BY_CATEGORY["etfs"])
        self.assertEqual(payload["crypto"], ["BTC/USD", "ETH/USD"])

    @patch("app.services.search.fetch_assets_catalog", new_callable=AsyncMock)
    def test_dynamic_mover_universe_persists_live_crypto_catalog(
        self,
        mock_fetch_assets_catalog,
    ):
        mock_fetch_assets_catalog.return_value = [
            {
                "symbol": "LTCUSD",
                "name": "Litecoin",
                "exchange": "CRYPTO",
                "status": "active",
                "tradable": True,
                "class": "crypto",
            },
            {
                "symbol": "MATIC/USD",
                "name": "Polygon",
                "exchange": "CRYPTO",
                "status": "active",
                "tradable": True,
                "class": "crypto",
            },
            {
                "symbol": "AAPL",
                "name": "Apple Inc.",
                "exchange": "NASDAQ",
                "status": "active",
                "tradable": True,
                "class": "us_equity",
            },
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            catalog_path = Path(temp_dir) / "symbol_catalog.json"
            with patch("app.services.search._catalog_path", return_value=catalog_path):
                payload = asyncio.run(
                    get_dynamic_mover_universe_symbols_by_category(force_refresh=True)
                )
                catalog_symbols = {
                    item["symbol"] for item in search_service.load_symbol_catalog(force=True)
                }

        self.assertIn("LTC/USD", payload["crypto"])
        self.assertIn("MATIC/USD", payload["crypto"])
        self.assertIn("LTC/USD", catalog_symbols)
        self.assertIn("MATIC/USD", catalog_symbols)

    @patch("app.services.search.fetch_assets_catalog", new_callable=AsyncMock)
    def test_degraded_crypto_universe_cache_retries_quickly_after_fallback(
        self,
        mock_fetch_assets_catalog,
    ):
        mock_fetch_assets_catalog.side_effect = [
            RuntimeError("temporary alpaca outage"),
            [
                {
                    "symbol": "LTCUSD",
                    "name": "Litecoin",
                    "exchange": "CRYPTO",
                    "status": "active",
                    "tradable": True,
                    "class": "crypto",
                },
                {
                    "symbol": "AAPL",
                    "name": "Apple Inc.",
                    "exchange": "NASDAQ",
                    "status": "active",
                    "tradable": True,
                    "class": "us_equity",
                },
            ],
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            catalog_path = Path(temp_dir) / "symbol_catalog.json"
            with patch("app.services.search._catalog_path", return_value=catalog_path):
                fallback_payload = asyncio.run(
                    get_dynamic_mover_universe_symbols_by_category(force_refresh=True)
                )
                self.assertEqual(
                    search_service._dynamic_crypto_mover_universe_ttl_seconds,
                    search_service._DEGRADED_MOVER_UNIVERSE_REFRESH_TTL_SECONDS,
                )
                search_service._dynamic_crypto_mover_universe_last_refresh_monotonic -= (
                    search_service._DEGRADED_MOVER_UNIVERSE_REFRESH_TTL_SECONDS + 1.0
                )

                recovered_payload = asyncio.run(
                    get_dynamic_mover_universe_symbols_by_category(force_refresh=False)
                )

        self.assertTrue(
            set(fallback_payload["crypto"]).issubset(
                set(DEFAULT_MOVER_UNIVERSE_BY_CATEGORY["crypto"])
            )
        )
        self.assertIn("LTC/USD", recovered_payload["crypto"])
        self.assertEqual(
            search_service._dynamic_crypto_mover_universe_ttl_seconds,
            search_service._MOVER_UNIVERSE_REFRESH_TTL_SECONDS,
        )
