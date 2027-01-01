import asyncio
import json
import os
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

try:
    from test_auth import BaseAPITestCase, ML_DEPENDENCIES_AVAILABLE, _generate_synthetic_rows
except ModuleNotFoundError:
    from tests.test_auth import BaseAPITestCase, ML_DEPENDENCIES_AVAILABLE, _generate_synthetic_rows


class _SlowForecastModel:
    def __getstate__(self):
        return {"prediction": 0.001}

    def __setstate__(self, state):
        time.sleep(0.1)
        self.prediction = state["prediction"]

    def predict(self, _frame):
        return [self.prediction]


def _exit_worker(parent_pid):
    if os.getpid() != parent_pid:
        os._exit(1)


class WorkerLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.forecasting import worker

        self.worker = worker
        self.addAsyncCleanup(worker.shutdown_forecast_worker)

    async def test_worker_reuses_process_and_recovers_after_exit(self):
        run = self.worker.run_forecast_job
        pid = await run(os.getpid)
        self.assertNotEqual(pid, os.getpid())
        self.assertEqual(await run(os.getpid), pid)
        with self.assertRaises(self.worker.ForecastWorkerUnavailable):
            await run(_exit_worker, os.getpid())
        self.assertNotEqual(await run(os.getpid), pid)

    async def test_cancelled_job_keeps_capacity_until_completion(self):
        run = self.worker.run_forecast_job
        pid = await run(os.getpid)
        task = asyncio.create_task(run(time.sleep, 0.1))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(self.worker.ForecastWorkerUnavailable):
            await run(os.getpid)
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(await run(os.getpid), pid)


class ForecastModelCacheTests(unittest.TestCase):
    def setUp(self):
        from app.forecasting import training

        training._loaded_model_cache.clear()

    def tearDown(self):
        from app.forecasting import training

        training._loaded_model_cache.clear()

    def test_loaded_model_cache_evicts_old_versions(self):
        from app.forecasting import training

        class DummyJoblib:
            def load(self, path):
                return {"primaryModel": f"bundle:{Path(path).parent.name}"}

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for version in ("v1", "v2", "v3"):
                version_dir = root / version
                version_dir.mkdir(parents=True, exist_ok=True)
                (version_dir / "model.joblib").write_text("dummy")
                (version_dir / "metadata.json").write_text(json.dumps({"modelVersion": version}))

            with patch.object(training, "_require_ml_dependencies", return_value={"joblib": DummyJoblib()}), patch.object(
                training,
                "_version_dir",
                side_effect=lambda version: root / version,
            ):
                training.load_trained_model("v1")
                training.load_trained_model("v2")
                training.load_trained_model("v3")

        self.assertEqual(list(training._loaded_model_cache.keys()), [root / "v3"])


@unittest.skipUnless(ML_DEPENDENCIES_AVAILABLE, "ML dependencies are not installed")
class RecursiveForecastFeatureTests(unittest.TestCase):
    def test_recursive_zero_volume_keeps_finite_features(self):
        from app.forecasting.feature_engineering import RecursiveSymbolFeatureState

        rows = _generate_synthetic_rows(date(2022, 1, 3), 420, 100.0, 0.0018)
        rows[-14]["volume"] = 0
        state = RecursiveSymbolFeatureState(rows, symbol="ETH/USD")
        self.assertEqual(state.latest_snapshot()["day_of_week"], rows[-1]["date"].weekday())
        self.assertGreater(state.latest_snapshot()["volume_std_20d"], 0)
        state.append({**rows[-1], "date": rows[-1]["date"] + timedelta(days=1)})
        features = state.latest_snapshot()
        self.assertEqual(features["volume_change_1d"], 0)
        self.assertGreater(features["volume_std_20d"], 0)
        for step in range(1, 22):
            state.append({**rows[-1], "date": rows[-1]["date"] + timedelta(days=step + 1),
                          "close": rows[-1]["close"] + step, "volume": 0})
        self.assertEqual(state.latest_snapshot()["relative_volume_20"], 0)
        self.assertEqual(state.latest_snapshot()["volume_change_1d"], 0)

    def test_inference_frame_preserves_order_values_and_missing_defaults(self):
        import pandas as pd
        from app.forecasting import training

        columns = ["spy_return_1d", "missing", "return_1d", "symbol_aapl"]
        row = {"return_1d": -0.0125, "symbol_aapl": 1.0, "spy_return_1d": 0.003, "extra": 2.0}
        expected = pd.DataFrame([{column: row.get(column, 0.0) for column in columns}])
        with patch.object(training, "_require_ml_dependencies", side_effect=AssertionError("Training imports")):
            actual = training._coerce_feature_frame(columns, row)
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)

    def test_incremental_features_match_full_frame_recomputation(self):
        from app.forecasting.feature_engineering import (
            RecursiveSymbolFeatureState,
            build_latest_symbol_feature_snapshot,
        )

        rows = _generate_synthetic_rows(date(2022, 1, 3), 420, 100.0, 0.0018)
        full_rows = list(rows)
        state = RecursiveSymbolFeatureState(rows, symbol="AAPL", symbol_feature_symbols=[])

        for step in range(90):
            expected = build_latest_symbol_feature_snapshot(
                full_rows,
                symbol="AAPL",
                symbol_feature_symbols=[],
            )
            actual = state.latest_snapshot()

            self.assertEqual(set(actual), set(expected))
            for feature, expected_value in expected.items():
                self.assertAlmostEqual(actual[feature], expected_value, places=10, msg=feature)

            previous = full_rows[-1]
            predicted_close = float(previous["close"]) * (1.001 + (step * 0.00001))
            next_row = {
                "date": previous["date"] + timedelta(days=1),
                "open": predicted_close,
                "high": predicted_close,
                "low": predicted_close,
                "close": predicted_close,
                "volume": previous["volume"],
            }
            full_rows.append(next_row)
            state.append(next_row)

    def test_model_loading_and_forecast_cpu_do_not_block_the_event_loop(self):
        import joblib

        from app.forecasting import training
        from app.forecasting.feature_engineering import (
            build_benchmark_feature_snapshot,
            build_latest_symbol_feature_snapshot,
        )
        from app.schemas.forecasts import PredictionRequest

        rows = _generate_synthetic_rows(date(2022, 1, 3), 420, 100.0, 0.0018)
        feature_columns = list(
            {
                **build_latest_symbol_feature_snapshot(rows, symbol="AAPL", symbol_feature_symbols=[]),
                **build_benchmark_feature_snapshot({"SPY": rows, "QQQ": rows}),
            }
        )

        metadata = {
            "featureColumns": feature_columns,
            "symbolFeatureSymbols": [],
            "metrics": {
                "maePrice": 1.0,
                "rmsePrice": 1.0,
                "maeReturn": 1.0,
                "directionalAccuracy": 0.5,
            },
            "modelVersion": "event-loop-test",
            "trainedThroughDate": "2025-12-31",
            "supportedDirectHorizons": [1],
        }

        async def scenario():
            ticks = []
            running = True

            async def heartbeat():
                while running:
                    ticks.append(time.perf_counter())
                    await asyncio.sleep(0.005)

            forecast_days = [date(2024, 1, 2) + timedelta(days=day) for day in range(130)]
            with patch.object(
                training,
                "fetch_daily_bar_rows",
                new=AsyncMock(return_value=rows),
            ), patch.object(
                training,
                "fetch_market_calendar",
                new=AsyncMock(return_value=forecast_days),
            ):
                heartbeat_task = asyncio.create_task(heartbeat())
                await asyncio.sleep(0.02)
                await training.predict_forecast(
                    PredictionRequest(
                        symbol="AAPL", horizonDays=90, historyWindowDays=365, modelVersion="event-loop-test"
                    )
                )
                await asyncio.sleep(0.02)
                running = False
                await heartbeat_task

            return max((later - earlier for earlier, later in zip(ticks, ticks[1:])), default=0.0)

        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(os.environ, {"PREDICTION_MODEL_DIR": temp_dir}):
            model_dir = Path(temp_dir) / "event-loop-test"
            model_dir.mkdir()
            joblib.dump(_SlowForecastModel(), model_dir / "model.joblib")
            (model_dir / "metadata.json").write_text(json.dumps(metadata))
            max_gap = asyncio.run(scenario())
        self.assertLess(max_gap, 0.1)

    def test_flat_recursive_window_keeps_existing_value_error_contract(self):
        from app.forecasting.feature_engineering import RecursiveSymbolFeatureState

        rows = _generate_synthetic_rows(date(2022, 1, 3), 420, 100.0, 0.0018)
        state = RecursiveSymbolFeatureState(rows, symbol="AAPL", symbol_feature_symbols=[])
        close = float(rows[-1]["close"])
        volume = rows[-1]["volume"]
        next_date = rows[-1]["date"]
        for _ in range(51):
            next_date += timedelta(days=1)
            state.append(
                {
                    "date": next_date,
                    "open": close,
                    "high": close,
                    "low": close,
                    "close": close,
                    "volume": volume,
                }
            )

        with self.assertRaisesRegex(ValueError, "Not enough historical data"):
            state.latest_snapshot()


class ForecastConcurrencyTests(unittest.TestCase):
    @staticmethod
    def _response_payload():
        return {
            "symbol": "AAPL",
            "lastActualClose": 100.0,
            "predictedNextDayReturn": 1.0,
            "predictedNextDayClose": 101.0,
            "forecastHorizonDays": 1,
            "historicalSeries": [{"date": "2026-01-01", "close": 100.0}],
            "forecastSeries": [
                {
                    "date": "2026-01-02",
                    "predictedClose": 101.0,
                    "predictedReturnPct": 1.0,
                }
            ],
            "predictedReturnPctOverHorizon": 1.0,
            "metrics": {
                "maePrice": 1.0,
                "rmsePrice": 1.0,
                "maeReturn": 1.0,
                "directionalAccuracy": 0.5,
            },
            "featureImportances": [],
            "modelVersion": "test",
            "trainedThroughDate": "2025-12-31",
        }

    def test_busy_forecast_is_rejected_and_capacity_is_released(self):
        from app.main import app

        async def scenario():
            started = asyncio.Event()
            release = asyncio.Event()
            call_count = 0

            async def slow_forecast(_payload):
                nonlocal call_count
                call_count += 1
                if call_count == 1:
                    started.set()
                    await release.wait()
                return self._response_payload()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                with patch("app.forecasting.inference.predict_forecast", side_effect=slow_forecast):
                    first = asyncio.create_task(
                        client.post("/predict/forecast", json={"symbol": "AAPL", "horizonDays": 1})
                    )
                    await asyncio.wait_for(started.wait(), timeout=1)
                    second = await client.post(
                        "/predict/forecast",
                        json={"symbol": "AAPL", "horizonDays": 1},
                    )
                    release.set()
                    first_response = await asyncio.wait_for(first, timeout=1)
                    third = await client.post(
                        "/predict/forecast",
                        json={"symbol": "AAPL", "horizonDays": 1},
                    )

            self.assertEqual(first_response.status_code, 200)
            self.assertEqual(second.status_code, 429)
            self.assertEqual(second.headers.get("retry-after"), "2")
            self.assertEqual(third.status_code, 200)
            self.assertEqual(call_count, 2)

        asyncio.run(scenario())


@unittest.skipUnless(ML_DEPENDENCIES_AVAILABLE, "ML dependencies are not installed")
class PredictionPipelineTests(BaseAPITestCase):
    def test_crypto_forecast_uses_calendar_days_and_handles_zero_volume(self):
        import joblib
        from app.forecasting import training
        from app.forecasting.feature_engineering import build_latest_symbol_feature_snapshot

        rows = self._mock_bars_for_symbol("AAPL")
        for index, row in enumerate(rows):
            row["date"] = date(2026, 12, 31) - timedelta(days=len(rows) - index - 1)
        rows[-14]["volume"] = 0
        rows[-3]["volume"] = 0
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"PREDICTION_MODEL_DIR": root}):
            version = Path(root, "crypto-test")
            version.mkdir()
            joblib.dump(_SlowForecastModel(), version / "model.joblib")
            metadata = {
                "featureColumns": list(build_latest_symbol_feature_snapshot(rows, symbol="ETH/USD")),
                "modelVersion": version.name, "trainedThroughDate": "2026-03-19",
                "metrics": {"maePrice": 1, "rmsePrice": 2, "maeReturn": 1, "directionalAccuracy": 0.5},
            }
            (version / "metadata.json").write_text(json.dumps(metadata))
            with (
                patch.object(training, "fetch_daily_bar_rows") as fetch,
                patch.object(training, "fetch_market_calendar") as calendar,
            ):
                def history(symbol, **kwargs):
                    if symbol in ("ETH/USD", "BTC/USD"):
                        return rows
                    return self._mock_bars_for_symbol(symbol)

                fetch.side_effect = history
                headers = self.auth_headers(self.register_and_login())
                for symbol in ("ETH/USD", "BTC/USD"):
                    request = {"symbol": symbol, "horizonDays": 14, "modelVersion": version.name}
                    guest = self.client.post("/predict/forecast", json=request)
                    self.assertEqual(guest.status_code, 200, guest.text)
                    signed = self.client.post("/predict/forecast", json=request, headers=headers)
                    self.assertEqual(guest.json(), signed.json())
                    self.assertEqual(
                        [point["date"] for point in guest.json()["forecastSeries"]],
                        [(date(2027, 1, 1) + timedelta(days=i)).isoformat() for i in range(14)],
                    )
                calendar.assert_not_awaited()
                self.assertEqual(self.client.get("/simulate/history", headers=headers).json(), [])
                fetch.side_effect = None
                fetch.return_value = []
                missing = self.client.post("/predict/forecast", json=request)
                self.assertEqual(missing.status_code, 400)
                self.assertIn("historical", missing.json()["detail"])

    def test_guest_forecast_matches_authenticated_forecast_without_history(self):
        request = {"symbol": "AAPL", "horizonDays": 1}
        with patch(
            "app.forecasting.inference.predict_forecast",
            return_value=ForecastConcurrencyTests._response_payload(),
        ):
            guest = self.client.post("/predict/forecast", json=request)
            self.assertEqual(guest.status_code, 200)
            headers = self.auth_headers(self.register_and_login())
            signed = self.client.post("/predict/forecast", json=request, headers=headers)
            self.assertEqual(signed.status_code, 200)
            self.assertEqual(guest.json(), signed.json())
            self.assertEqual(self.client.get("/simulate/history", headers=headers).json(), [])

    @staticmethod
    def _mock_bars_for_symbol(symbol: str):
        base = {
            "AAPL": (100.0, 0.0018),
            "MSFT": (210.0, 0.0012),
            "SPY": (400.0, 0.0006),
            "QQQ": (350.0, 0.0008),
        }
        start_price, slope = base.get(symbol, (150.0, 0.001))
        return _generate_synthetic_rows(date(2022, 1, 3), 420, start_price, slope)

    @patch("app.forecasting.training.fetch_daily_bar_rows", new_callable=AsyncMock)
    def test_training_pipeline_creates_artifacts(self, mock_fetch_daily_bar_rows):
        async def side_effect(symbol, start=None, end=None, asset_class=None):
            return self._mock_bars_for_symbol(symbol)

        mock_fetch_daily_bar_rows.side_effect = side_effect

        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
            os.environ,
            {"PREDICTION_MODEL_DIR": temp_dir},
            clear=False,
        ):
            from app.forecasting.training import train_random_forest_forecaster

            metadata = asyncio.run(
                train_random_forest_forecaster(
                    symbols=["AAPL", "MSFT"],
                    version="test_model",
                    lookback_days=900,
                )
            )

            self.assertEqual(metadata["modelVersion"], "test_model")
            self.assertEqual(metadata["splitStrategy"], "date_grouped_holdout")
            self.assertEqual(metadata["supportedDirectHorizons"], [1, 5, 10])
            self.assertIn("modelType", metadata)
            self.assertIn("walkForwardFolds", metadata)
            self.assertLess(metadata["trainWindow"]["end"], metadata["testWindow"]["start"])
            model_dir = os.path.join(temp_dir, "test_model")
            self.assertTrue(os.path.exists(os.path.join(model_dir, "model.joblib")))
            self.assertTrue(os.path.exists(os.path.join(model_dir, "metadata.json")))
            self.assertTrue(os.path.exists(os.path.join(model_dir, "feature_importances.json")))
            self.assertTrue(os.path.exists(os.path.join(model_dir, "model_comparison.json")))
            self.assertTrue(os.path.exists(os.path.join(model_dir, "per_symbol_metrics.json")))
            self.assertTrue(os.path.exists(os.path.join(model_dir, "per_symbol_actual_vs_predicted.json")))
            self.assertTrue(os.path.exists(os.path.join(model_dir, "holdout_strategy_metrics.json")))
            self.assertTrue(os.path.exists(os.path.join(model_dir, "interval_calibration.json")))
            self.assertTrue(os.path.isdir(os.path.join(model_dir, "top_symbol_charts")))

            with open(os.path.join(model_dir, "model_comparison.json")) as handle:
                comparison = json.loads(handle.read())
            self.assertIn("winner", comparison)
            self.assertGreater(len(comparison["candidateResults"]), 0)

    def test_feature_engineering_builds_expected_columns_without_leakage(self):
        from app.forecasting.feature_engineering import build_training_dataset

        symbol_rows = {
            "AAPL": self._mock_bars_for_symbol("AAPL"),
            "MSFT": self._mock_bars_for_symbol("MSFT"),
        }
        benchmark_rows = {
            "SPY": self._mock_bars_for_symbol("SPY"),
            "QQQ": self._mock_bars_for_symbol("QQQ"),
        }

        dataset, feature_columns, symbol_feature_symbols = build_training_dataset(symbol_rows, benchmark_rows)

        self.assertIn("return_1d", feature_columns)
        self.assertIn("intraday_return", feature_columns)
        self.assertIn("relative_volume_5", feature_columns)
        self.assertIn("rsi_14", feature_columns)
        self.assertIn("spy_return_1d", feature_columns)
        self.assertIn("qqq_range_pct", feature_columns)
        self.assertIn("symbol_aapl", feature_columns)
        self.assertNotIn("target_next_return", feature_columns)
        self.assertNotIn("next_close", feature_columns)
        self.assertIn("target_next_return_5d", dataset.columns)
        self.assertEqual(symbol_feature_symbols, ["AAPL", "MSFT"])
        self.assertGreater(len(dataset), 0)

    def test_holdout_plot_frame_groups_observations_into_readable_line_series(self):
        import pandas as pd

        from app.forecasting.training import _build_holdout_plot_frame

        test_frame = pd.DataFrame(
            {
                "date": [date(2024, 4, 1), date(2024, 4, 1), date(2024, 4, 2)],
                "next_close": [100.0, 200.0, 150.0],
            }
        )
        predicted_prices = [110.0, 190.0, 140.0]

        plot_frame = _build_holdout_plot_frame(test_frame, predicted_prices)

        self.assertEqual(len(plot_frame), 2)
        self.assertEqual(plot_frame.iloc[0]["date"].date(), date(2024, 4, 1))
        self.assertAlmostEqual(plot_frame.iloc[0]["actual_next_close"], 150.0, places=4)
        self.assertAlmostEqual(plot_frame.iloc[0]["predicted_next_close"], 150.0, places=4)

    @patch("app.forecasting.training.fetch_market_calendar", new_callable=AsyncMock)
    @patch("app.forecasting.training.fetch_daily_bar_rows", new_callable=AsyncMock)
    def test_prediction_endpoint_returns_forecast_and_portfolio_growth(
        self,
        mock_fetch_daily_bar_rows,
        mock_fetch_market_calendar,
    ):
        token = self.register_and_login(email="predict@example.com")

        async def bar_side_effect(symbol, start=None, end=None, asset_class=None):
            return self._mock_bars_for_symbol(symbol)

        mock_fetch_daily_bar_rows.side_effect = bar_side_effect
        mock_fetch_market_calendar.return_value = [
            date(2024, 4, 2),
            date(2024, 4, 3),
            date(2024, 4, 4),
            date(2024, 4, 5),
            date(2024, 4, 8),
        ]

        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
            os.environ,
            {"PREDICTION_MODEL_DIR": temp_dir},
            clear=False,
        ):
            from app.forecasting.training import train_random_forest_forecaster

            asyncio.run(
                train_random_forest_forecaster(
                    symbols=["AAPL", "MSFT"],
                    version="test_model",
                    lookback_days=900,
                )
            )

            response = self.client.post(
                "/predict/forecast",
                headers=self.auth_headers(token),
                json={
                    "symbol": "AAPL",
                    "horizonDays": 5,
                    "initialAmount": 1000,
                    "historyWindowDays": 300,
                    "modelVersion": "test_model",
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["symbol"], "AAPL")
        self.assertEqual(payload["forecastHorizonDays"], 5)
        self.assertEqual(len(payload["forecastSeries"]), 5)
        self.assertGreater(len(payload["historicalSeries"]), 0)
        self.assertIn("metrics", payload)
        self.assertIn("projectedEndValue", payload)
        self.assertGreater(len(payload["featureImportances"]), 0)
        self.assertIn("modelType", payload)
        self.assertIn("forecastMethodUsed", payload)
        self.assertEqual(payload["supportedDirectHorizons"], [1, 5, 10])
        self.assertEqual(payload["predictionIntervalLevel"], 0.8)
        self.assertEqual(payload["intervalSource"], "walk_forward_residual_quantiles")
        self.assertEqual(payload["forecastMethodUsed"], "direct_5d_anchored")
        self.assertIn("predictedCloseLow", payload["forecastSeries"][0])
        self.assertIn("predictedCloseHigh", payload["forecastSeries"][0])
        self.assertLessEqual(
            payload["forecastSeries"][0]["predictedCloseLow"],
            payload["forecastSeries"][0]["predictedClose"],
        )
        self.assertGreaterEqual(
            payload["forecastSeries"][0]["predictedCloseHigh"],
            payload["forecastSeries"][0]["predictedClose"],
        )

    def test_prediction_endpoint_returns_503_when_model_artifacts_are_missing(self):
        token = self.register_and_login(email="missing-model@example.com")
        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
            os.environ,
            {"PREDICTION_MODEL_DIR": temp_dir},
            clear=False,
        ):
            response = self.client.post(
                "/predict/forecast",
                headers=self.auth_headers(token),
                json={
                    "symbol": "AAPL",
                    "horizonDays": 5,
                    "historyWindowDays": 300,
                },
            )

        self.assertEqual(response.status_code, 503)
