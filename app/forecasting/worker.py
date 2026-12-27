"""Run forecast CPU work outside the API interpreter and its garbage collector."""

import asyncio
import multiprocessing
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from threading import Lock

from anyio import CancelScope


class ForecastWorkerUnavailable(Exception):
    pass


_lock = Lock()
_pool: ProcessPoolExecutor | None = None
_pending: Future | None = None
_closing = False


def _submit(operation, *args):
    global _pool, _pending
    with _lock:
        # The route limits requests. Also bound work after cancellation or
        # when the forecasting service is called directly.
        if _closing or (_pending is not None and not _pending.done()):
            raise ForecastWorkerUnavailable("The forecast worker is busy.")
        try:
            if _pool is None:
                _pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
            _pending = _pool.submit(operation, *args)
        except (BrokenProcessPool, OSError) as exc:
            if _pool is not None:
                _pool.shutdown(wait=False)
                _pool = None
            raise ForecastWorkerUnavailable("The forecast worker is unavailable. Please try again.") from exc
        return _pool, _pending


async def run_forecast_job(operation, *args):
    global _pool, _pending
    pool, job = _submit(operation, *args)
    try:
        result = asyncio.wrap_future(job)
        try:
            return await asyncio.shield(result)
        except asyncio.CancelledError:
            # Keep the route's capacity until the running job finishes.
            with CancelScope(shield=True):
                await asyncio.gather(result, return_exceptions=True)
            raise
    except BrokenProcessPool as exc:
        with _lock:
            if _pool is pool:
                _pool.shutdown(wait=False)
                _pool = None
        raise ForecastWorkerUnavailable("The forecast worker is unavailable. Please try again.") from exc
    finally:
        with _lock:
            if _pending is job and job.done():
                _pending = None


async def shutdown_forecast_worker():
    global _pool, _pending, _closing
    with _lock:
        if _pool is None or _closing:
            return
        _closing = True
        pool = _pool
    try:
        await asyncio.to_thread(pool.shutdown, wait=True, cancel_futures=True)
    finally:
        with _lock:
            _pool = None
            _pending = None
            _closing = False
