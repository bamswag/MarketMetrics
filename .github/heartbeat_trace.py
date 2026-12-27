"""Disposable trace for the original forecast heartbeat test."""
import functools
import gc
import inspect
import json
import os
import sys
import textwrap
import threading
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from anyio import to_thread
from app.forecasting import training
from test_forecasting import RecursiveForecastFeatureTests as Tests

target = "test_model_loading_and_forecast_cpu_do_not_block_the_event_loop"
clock = time.perf_counter_ns
events, ticks, collections = [], [], {}
run_sync = to_thread.run_sync

def sample():
    tid = threading.get_native_id()
    try:
        sched = list(map(int, Path(f"/proc/self/task/{tid}/schedstat").read_text().split()))
    except OSError:
        sched = [0, 0, 0]
    return (clock(), time.thread_time_ns(), time.process_time_ns(), *sched)

def tick():
    ticks.append(sample())

def gc_hook(phase, info):
    key = (threading.get_native_id(), info["generation"])
    if phase == "start":
        collections[key] = sample()
    elif key in collections:
        events.append(("gc" + str(key[1]), key[0], collections.pop(key), sample()))

def timed(fn, label):
    @functools.wraps(fn)
    def call(*args, **kwargs):
        start = sample()
        try:
            return fn(*args, **kwargs)
        finally:
            events.append((label, threading.get_native_id(), start, sample()))
    return call

async def dispatch(fn, *args, **kwargs):
    label = "inference" if isinstance(fn, functools.partial) else "loader"
    start = sample()
    try:
        return await run_sync(timed(fn, label), *args, **kwargs)
    finally:
        events.append(("dispatch-" + label, threading.get_native_id(), start, sample()))

def report():
    left, right = max(zip(ticks, ticks[1:]), key=lambda p: p[1][0]-p[0][0])
    zero = ticks[0][0]
    ms = lambda n: round(n/1e6, 3)
    def span(a, b):
        return dict(start=ms(a[0]-zero), end=ms(b[0]-zero), wall=ms(b[0]-a[0]),
                    threadCPU=ms(b[1]-a[1]), processCPU=ms(b[2]-a[2]),
                    runQueue=ms(b[4]-a[4]), switches=b[5]-a[5])
    phases = [dict(phase=name, tid=tid, **span(a,b)) for name,tid,a,b in events]
    print("TRACE", json.dumps(dict(main=threading.get_native_id(), gap=span(left,right),
          phases=phases, heartbeatCount=len(ticks))), flush=True)

source = textwrap.dedent(inspect.getsource(getattr(Tests, target)))
assert source.count("ticks.append(time.perf_counter())") == 1
assert source.count("self.assertLess(max_gap, 0.1)") == 1
source = source.replace("ticks.append(time.perf_counter())", "ticks.append(time.perf_counter()); tick()")
source = source.replace("self.assertLess(max_gap, 0.1)", "report(); self.assertLess(max_gap, 0.1)")
scope = dict(getattr(Tests, target).__globals__, tick=tick, report=report)
exec(source, scope)
original = scope[target]

def traced(self):
    print("BEFORE", json.dumps(dict(order=sys.argv[1], counts=gc.get_count(),
          collections=[s["collections"] for s in gc.get_stats()],
          models=len(training._loaded_model_cache),
          direct=sum(len(item[1].get("directModels", {}))
                     for item in training._loaded_model_cache.values()))), flush=True)
    ticks.clear()
    events.clear()
    collections.clear()
    with ExitStack() as stack:
        gc.callbacks.append(gc_hook)
        stack.callback(gc.callbacks.remove, gc_hook)
        stack.enter_context(patch.object(to_thread, "run_sync", dispatch))
        for name in ("build_benchmark_feature_snapshot", "RecursiveSymbolFeatureState",
                     "get_symbol_asset_class", "normalize_catalog_symbol", "PredictionResponse"):
            stack.enter_context(patch.object(training, name, timed(getattr(training, name), name)))
        original(self)

setattr(Tests, target, traced)
def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test

tests = list(flatten(unittest.defaultTestLoader.discover("tests")))
positions = [i for i, test in enumerate(tests) if type(test) is Tests and test._testMethodName == target]
assert len(positions) == 1
print("POSITION", positions[0] + 1, "of", len(tests), flush=True)
if sys.argv[1] == "first":
    tests.insert(0, tests.pop(positions[0]))
else:
    assert sys.argv[1] == "usual"
suite = unittest.TestSuite(tests)
result = unittest.TextTestRunner().run(suite)
sys.exit(not result.wasSuccessful())
