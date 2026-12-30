import asyncio
import time
import unittest
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

from app.services import price_history as price_history_service


class PriceHistoryCacheTests(unittest.TestCase):
    def setUp(self):
        price_history_service._history_cache.clear()
        price_history_service._history_locks.clear()

    def tearDown(self):
        price_history_service._history_cache.clear()
        price_history_service._history_locks.clear()

    @patch("app.services.price_history.fetch_daily_close_series", new_callable=AsyncMock)
    def test_stale_entries_are_evicted_on_write(self, mock_fetch_daily_close_series):
        start = date.today() - timedelta(days=30)
        end = date.today()
        stale_key = ("STALE", "us_equity", start.isoformat(), end.isoformat())

        price_history_service._history_cache[stale_key] = (
            time.time() - (price_history_service._CACHE_HARD_TTL_SECONDS + 5),
            [(start, 100.0)],
        )
        price_history_service._history_locks[stale_key] = object()

        fresh_series = [(end, 120.0)]
        mock_fetch_daily_close_series.return_value = fresh_series

        result = asyncio.run(
            price_history_service.get_daily_close_series_cached("AAPL", start=start, end=end)
        )

        self.assertEqual(result, fresh_series)
        self.assertNotIn(stale_key, price_history_service._history_cache)
        self.assertNotIn(stale_key, price_history_service._history_locks)

    @patch("app.services.price_history.fetch_daily_close_series", new_callable=AsyncMock)
    def test_cache_overflow_trims_oldest_entries_and_their_locks(self, mock_fetch_daily_close_series):
        original_max_size = price_history_service._CACHE_MAX_SIZE
        original_hard_ttl = price_history_service._CACHE_HARD_TTL_SECONDS
        price_history_service._CACHE_MAX_SIZE = 4
        price_history_service._CACHE_HARD_TTL_SECONDS = 3600

        try:
            base_start = date.today() - timedelta(days=60)
            base_end = date.today()
            now = time.time()

            seeded_keys = []
            for index in range(4):
                symbol = f"SYM{index}"
                key = (
                    symbol,
                    "us_equity",
                    base_start.isoformat(),
                    base_end.isoformat(),
                )
                seeded_keys.append(key)
                price_history_service._history_cache[key] = (
                    now - (100 - index),
                    [(base_end, float(index))],
                )
                price_history_service._history_locks[key] = object()

            mock_fetch_daily_close_series.return_value = [(base_end, 999.0)]

            asyncio.run(
                price_history_service.get_daily_close_series_cached(
                    "NEWSYM",
                    start=base_start,
                    end=base_end,
                )
            )

            self.assertLessEqual(
                len(price_history_service._history_cache),
                price_history_service._CACHE_MAX_SIZE,
            )
            self.assertNotIn(seeded_keys[0], price_history_service._history_cache)
            self.assertNotIn(seeded_keys[0], price_history_service._history_locks)
            self.assertNotIn(seeded_keys[1], price_history_service._history_cache)
            self.assertNotIn(seeded_keys[1], price_history_service._history_locks)
        finally:
            price_history_service._CACHE_MAX_SIZE = original_max_size
            price_history_service._CACHE_HARD_TTL_SECONDS = original_hard_ttl


class RefreshConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        service = price_history_service
        day = date(2026, 1, 1)
        self.caches = (
            (service.get_daily_close_series_cached, "fetch_daily_close_series",
             service._history_cache, service._history_locks, "_CACHE_MAX_SIZE",
             ("AAPL", "us_equity", None, None), [(day, 100.0)]),
            (service.get_daily_bar_series_cached, "fetch_daily_bar_rows",
             service._bar_history_cache, service._bar_history_locks, "_BAR_CACHE_MAX_SIZE",
             ("AAPL", "us_equity", None, None), [{"date": day, "close": 100.0}]),
            (service.get_earliest_available_close_date_cached, "fetch_earliest_available_close_date",
             service._earliest_date_cache, service._earliest_date_locks, "_EARLIEST_DATE_CACHE_MAX_SIZE",
             ("AAPL", "us_equity", None), day),
        )
        for _, _, cache, locks, *_ in self.caches:
            cache.clear()
            locks.clear()
            self.addCleanup(cache.clear)
            self.addCleanup(locks.clear)
        asset_class = patch.object(service, "get_symbol_asset_class", return_value="us_equity")
        asset_class.start()
        self.addCleanup(asset_class.stop)

    async def test_eviction_during_active_refresh(self):
        for read, provider, cache, locks, capacity, key, value in self.caches:
            for mode in ("expiry", "overflow"):
                with self.subTest(provider=provider, mode=mode):
                    cache.clear()
                    locks.clear()
                    age = 86400 if mode == "expiry" else 60
                    cache[key] = (time.time() - age, value)
                    started, release = asyncio.Event(), asyncio.Event()

                    async def fetch(symbol, **kwargs):
                        if symbol == "AAPL":
                            started.set()
                            await release.wait()
                        return value

                    with (
                        patch.object(price_history_service, capacity, 2),
                        patch.object(price_history_service, provider, side_effect=fetch) as mock,
                    ):
                        first = asyncio.create_task(read("AAPL", min_ttl_seconds=1))
                        await asyncio.wait_for(started.wait(), 2)
                        await asyncio.wait_for(read("MSFT"), 2)
                        if mode == "overflow":
                            await asyncio.wait_for(read("NVDA"), 2)
                        self.assertNotIn(key, cache)
                        second = asyncio.create_task(read("AAPL", min_ttl_seconds=1))
                        await asyncio.sleep(0)
                        release.set()
                        results = await asyncio.wait_for(asyncio.gather(first, second), 2)
                        self.assertEqual(results, [value, value])
                        calls = [call for call in mock.await_args_list if call.args[0] == "AAPL"]
                        self.assertEqual(len(calls), 1)
                        if isinstance(value, list):
                            self.assertIsNot(results[0], results[1])
                            if isinstance(value[0], dict):
                                self.assertIsNot(results[0][0], results[1][0])
                        self.assertFalse(locks)

    async def test_cancelled_waiter_and_owner_handoff(self):
        for read, provider, cache, locks, _, key, value in self.caches:
            with self.subTest(provider=provider):
                started = asyncio.Event()
                release = asyncio.Event()

                async def fetch(symbol, **kwargs):
                    started.set()
                    await release.wait()
                    return value

                with patch.object(price_history_service, provider, side_effect=fetch) as mock:
                    owner = asyncio.create_task(read("AAPL"))
                    await asyncio.wait_for(started.wait(), 2)
                    cancelled = asyncio.create_task(read("AAPL"))
                    waiter = asyncio.create_task(read("AAPL"))
                    await asyncio.sleep(0)
                    cancelled.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await cancelled
                    owner.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await owner
                    self.assertIn(key, locks)
                    follower = asyncio.create_task(read("AAPL"))
                    release.set()
                    self.assertEqual(await asyncio.wait_for(asyncio.gather(waiter, follower), 2), [value, value])
                    self.assertEqual(mock.await_count, 2)
                    self.assertFalse(locks)
                    self.assertEqual(await read("AAPL"), value)
                    self.assertEqual(mock.await_count, 2)

    async def test_failure_releases_waiters_and_unique_failed_keys(self):
        service = price_history_service
        evictions = (
            service._evict_stale_and_overflow,
            service._evict_stale_and_overflow_bars,
            service._evict_stale_and_overflow_earliest_dates,
        )
        for (read, provider, cache, locks, _, key, value), evict in zip(self.caches, evictions):
            with self.subTest(provider=provider):
                started, release = asyncio.Event(), asyncio.Event()
                cache[key] = (time.time() - 86400, value)
                handoff = []

                def evict_before_waiter_resumes():
                    lock = locks[key]
                    evict()
                    handoff.append((lock.locked(), locks.get(key) is lock))

                async def fail(symbol, **kwargs):
                    started.set()
                    await release.wait()
                    # Queue eviction before the owner wakes the first waiter.
                    asyncio.get_running_loop().call_soon(evict_before_waiter_resumes)
                    raise TimeoutError("fixture")

                with patch.object(price_history_service, provider, side_effect=fail) as mock:
                    owner = asyncio.create_task(read("AAPL"))
                    await asyncio.wait_for(started.wait(), 2)
                    waiters = [asyncio.create_task(read("AAPL")) for _ in range(8)]
                    await asyncio.sleep(0)
                    mock.side_effect = None
                    mock.return_value = value
                    release.set()
                    with self.assertRaises(TimeoutError):
                        await owner
                    self.assertEqual(await asyncio.wait_for(asyncio.gather(*waiters), 2), [value] * 8)
                    self.assertEqual(handoff, [(False, True)])
                    self.assertEqual(mock.await_count, 2)
                    self.assertFalse(locks)
                    mock.side_effect = TimeoutError("fixture")
                    for index in range(100):
                        with self.assertRaises(TimeoutError):
                            await read(f"FAILED{index}")
                    self.assertEqual(list(cache), [key])
                    self.assertFalse(locks)


if __name__ == "__main__":
    unittest.main()
