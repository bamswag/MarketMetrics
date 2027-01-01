from __future__ import annotations

import math
from collections import deque
from typing import Deque, Dict, Iterable, List, Optional, Sequence, Tuple


TARGET_HORIZONS: Tuple[int, ...] = tuple(range(1, 11))
EPSILON = 1e-9


def _require_dataframe_modules():
    import numpy as np
    import pandas as pd

    return pd, np


def rows_to_frame(rows: List[dict]):
    pd, _ = _require_dataframe_modules()
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame

    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values("date").reset_index(drop=True)

    for column in ("open", "high", "low", "close", "volume"):
        if column not in frame:
            if column == "volume":
                frame[column] = 0.0
            else:
                frame[column] = frame.get("close", 0.0)
        frame[column] = frame[column].astype(float)
    return frame


def _compute_rsi(close, window: int = 14):
    _, np = _require_dataframe_modules()
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window).mean()
    avg_loss = loss.rolling(window).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50.0)


def _target_columns(target_horizons: Sequence[int]) -> List[str]:
    columns: List[str] = []
    for horizon in target_horizons:
        if horizon == 1:
            columns.extend(["next_close", "target_next_return"])
        else:
            columns.extend([f"next_close_{horizon}d", f"target_next_return_{horizon}d"])
    return columns


def _symbol_feature_columns(symbol_feature_symbols: Sequence[str]) -> List[str]:
    ordered = [symbol.strip().upper() for symbol in symbol_feature_symbols if symbol]
    return [f"symbol_{symbol.lower()}" for symbol in ordered] + ["symbol_other_symbol"]


def _encode_symbol_features(symbol: str, symbol_feature_symbols: Sequence[str]) -> Dict[str, float]:
    normalized_symbol = symbol.strip().upper()
    encoded: Dict[str, float] = {}
    ordered = [item.strip().upper() for item in symbol_feature_symbols if item]
    matched = False
    for candidate in ordered:
        column = f"symbol_{candidate.lower()}"
        is_match = normalized_symbol == candidate
        encoded[column] = 1.0 if is_match else 0.0
        matched = matched or is_match
    encoded["symbol_other_symbol"] = 0.0 if matched else 1.0
    return encoded


def compute_close_features(
    frame,
    *,
    prefix: str = "",
    include_target: bool = True,
    target_horizons: Sequence[int] = TARGET_HORIZONS,
    allow_zero_volume: bool = False,
):
    pd, np = _require_dataframe_modules()

    if frame.empty:
        return frame

    enriched = frame[["date", "open", "high", "low", "close", "volume"]].copy()
    open_ = enriched["open"]
    high = enriched["high"]
    low = enriched["low"]
    close = enriched["close"]
    volume = enriched["volume"]

    prev_close = close.shift(1)
    daily_return = close.pct_change()

    candle_range = (high - low).clip(lower=0)
    candle_range_pct = candle_range / close.replace(0, np.nan)
    close_position = ((close - low) / candle_range.replace(0, np.nan)).clip(0, 1)
    body = (close - open_).abs()
    body_pct = body / close.replace(0, np.nan)
    upper_body = pd.concat([open_, close], axis=1).max(axis=1)
    lower_body = pd.concat([open_, close], axis=1).min(axis=1)
    upper_wick = (high - upper_body).clip(lower=0)
    lower_wick = (lower_body - low).clip(lower=0)
    intraday_return = (close - open_) / open_.replace(0, np.nan)
    overnight_gap = (open_ - prev_close) / prev_close.replace(0, np.nan)

    true_range = pd.concat(
        [
            candle_range,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    true_range_ratio = true_range / close.replace(0, np.nan)

    enriched[f"{prefix}intraday_return"] = intraday_return
    enriched[f"{prefix}overnight_gap"] = overnight_gap
    enriched[f"{prefix}range_pct"] = candle_range_pct
    enriched[f"{prefix}close_position_in_range"] = close_position.fillna(0.5)
    enriched[f"{prefix}body_pct"] = body_pct
    enriched[f"{prefix}upper_wick_pct"] = upper_wick / close.replace(0, np.nan)
    enriched[f"{prefix}lower_wick_pct"] = lower_wick / close.replace(0, np.nan)
    volume_changes = volume.pct_change()
    if allow_zero_volume:
        # A zero denominator has no defined percentage change. Use the model's
        # neutral feature default without dropping the latest price observation.
        volume_changes = volume_changes.mask(volume.shift(1) == 0, 0.0)
    enriched[f"{prefix}volume_change_1d"] = volume_changes
    enriched[f"{prefix}true_range_ratio"] = true_range_ratio
    enriched[f"{prefix}atr_ratio_14"] = true_range.rolling(14).mean() / close.replace(0, np.nan)

    for lag in (1, 2, 5, 10, 20):
        enriched[f"{prefix}return_{lag}d"] = close.pct_change(lag)

    for window in (5, 10, 20):
        enriched[f"{prefix}volatility_{window}d"] = daily_return.rolling(window).std() * np.sqrt(252)
        enriched[f"{prefix}range_mean_{window}d"] = candle_range_pct.rolling(window).mean()
        enriched[f"{prefix}range_std_{window}d"] = candle_range_pct.rolling(window).std()
        enriched[f"{prefix}volume_std_{window}d"] = volume_changes.rolling(window).std()

    for window in (5, 10, 20, 50):
        sma = close.rolling(window).mean()
        enriched[f"{prefix}sma_ratio_{window}"] = (close / sma) - 1

    for span in (5, 10, 20):
        ema = close.ewm(span=span, adjust=False).mean()
        enriched[f"{prefix}ema_ratio_{span}"] = (close / ema) - 1

    for window in (5, 20):
        avg_volume = volume.rolling(window).mean()
        relative_volume = volume / avg_volume.replace(0, np.nan)
        enriched[f"{prefix}relative_volume_{window}"] = (
            relative_volume.mask(avg_volume == 0, 0.0) if allow_zero_volume else relative_volume
        )

    enriched[f"{prefix}rsi_14"] = _compute_rsi(close, 14)
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    macd_signal = macd.ewm(span=9, adjust=False).mean()
    enriched[f"{prefix}macd_gap"] = macd - macd_signal

    rolling_mean_20 = close.rolling(20).mean()
    rolling_std_20 = close.rolling(20).std()
    upper_band = rolling_mean_20 + (2 * rolling_std_20)
    lower_band = rolling_mean_20 - (2 * rolling_std_20)
    band_width = (upper_band - lower_band).replace(0, np.nan)
    enriched[f"{prefix}bollinger_position"] = ((close - lower_band) / band_width).clip(0, 1)

    enriched[f"{prefix}day_of_week"] = enriched["date"].dt.dayofweek
    enriched[f"{prefix}month"] = enriched["date"].dt.month

    if include_target:
        for horizon in target_horizons:
            next_close_column = "next_close" if horizon == 1 else f"next_close_{horizon}d"
            target_column = "target_next_return" if horizon == 1 else f"target_next_return_{horizon}d"
            enriched[next_close_column] = close.shift(-horizon)
            enriched[target_column] = enriched[next_close_column] / close - 1

    enriched = enriched.replace([np.inf, -np.inf], np.nan)
    return enriched


def _benchmark_feature_frames(
    benchmark_rows: Dict[str, List[dict]],
    *,
    target_horizons: Sequence[int] = TARGET_HORIZONS,
):
    frames = {}
    for symbol, rows in benchmark_rows.items():
        benchmark_frame = compute_close_features(
            rows_to_frame(rows),
            prefix=f"{symbol.lower()}_",
            include_target=False,
            target_horizons=target_horizons,
        )
        feature_columns = [
            column
            for column in benchmark_frame.columns
            if column not in {"open", "high", "low", "close", "volume"}
        ]
        frames[symbol] = benchmark_frame[feature_columns]
    return frames


def build_training_dataset(
    symbol_rows: Dict[str, List[dict]],
    benchmark_rows: Dict[str, List[dict]],
    *,
    min_history: int = 252,
    target_horizons: Sequence[int] = TARGET_HORIZONS,
    symbol_feature_symbols: Optional[Sequence[str]] = None,
):
    pd, _ = _require_dataframe_modules()

    benchmark_frames = _benchmark_feature_frames(benchmark_rows, target_horizons=target_horizons)
    datasets = []
    used_symbols: List[str] = []

    for symbol, rows in symbol_rows.items():
        frame = compute_close_features(
            rows_to_frame(rows),
            include_target=True,
            target_horizons=target_horizons,
        )
        if frame.empty:
            continue

        frame["symbol"] = symbol
        frame["history_index"] = range(len(frame))

        for benchmark_frame in benchmark_frames.values():
            frame = frame.merge(benchmark_frame, on="date", how="left")

        frame = frame[frame["history_index"] >= min_history]
        frame = frame.dropna().reset_index(drop=True)
        if not frame.empty:
            datasets.append(frame)
            used_symbols.append(symbol.strip().upper())

    if not datasets:
        raise ValueError("Not enough historical data to build the training dataset.")

    ordered_symbols = sorted({symbol.strip().upper() for symbol in (symbol_feature_symbols or used_symbols) if symbol})
    dataset = pd.concat(datasets, ignore_index=True).sort_values(["date", "symbol"]).reset_index(drop=True)
    for column, value in _encode_symbol_features("placeholder", ordered_symbols).items():
        dataset[column] = 0.0
    for symbol in ordered_symbols:
        dataset.loc[dataset["symbol"] == symbol, f"symbol_{symbol.lower()}"] = 1.0
    dataset["symbol_other_symbol"] = (~dataset["symbol"].isin(ordered_symbols)).astype(float)

    excluded_columns = {
        "date",
        "symbol",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "history_index",
        *_target_columns(target_horizons),
    }
    feature_columns = [
        column
        for column in dataset.columns
        if column not in excluded_columns
    ]
    return dataset, feature_columns, ordered_symbols


def build_latest_feature_row(
    symbol_rows: List[dict],
    benchmark_rows: Dict[str, List[dict]],
    feature_columns: List[str],
    *,
    symbol: str,
    symbol_feature_symbols: Optional[Sequence[str]] = None,
):
    frame = compute_close_features(rows_to_frame(symbol_rows), include_target=False)
    frame["history_index"] = range(len(frame))

    for benchmark_frame in _benchmark_feature_frames(benchmark_rows).values():
        frame = frame.merge(benchmark_frame, on="date", how="left")

    frame = frame[frame["history_index"] >= 252].dropna().reset_index(drop=True)
    if frame.empty:
        raise ValueError("Not enough historical data to generate prediction features.")

    latest = frame.iloc[-1].to_dict()
    latest.update(_encode_symbol_features(symbol, symbol_feature_symbols or []))
    return {
        column: latest[column]
        for column in feature_columns
        if column in latest
    }


def build_benchmark_feature_snapshot(benchmark_rows: Dict[str, List[dict]]) -> Dict[str, float]:
    snapshot: Dict[str, float] = {}
    for symbol, rows in benchmark_rows.items():
        frame = compute_close_features(
            rows_to_frame(rows),
            prefix=f"{symbol.lower()}_",
            include_target=False,
        ).dropna()
        if frame.empty:
            raise ValueError(f"Not enough benchmark history for {symbol}.")
        latest = frame.iloc[-1]
        for column in frame.columns:
            if column not in {"date", "open", "high", "low", "close", "volume"}:
                snapshot[column] = latest[column]
    return snapshot


def build_latest_symbol_feature_snapshot(
    symbol_rows: List[dict],
    *,
    symbol: str,
    symbol_feature_symbols: Optional[Sequence[str]] = None,
) -> Dict[str, float]:
    frame = compute_close_features(
        rows_to_frame(symbol_rows), include_target=False, allow_zero_volume="/" in symbol,
    )
    frame["history_index"] = range(len(frame))
    frame = frame[frame["history_index"] >= 252].dropna().reset_index(drop=True)
    if frame.empty:
        raise ValueError("Not enough historical data to generate prediction features.")
    latest = frame.iloc[-1].to_dict()
    result = {
        column: latest[column]
        for column in frame.columns
        if column not in {"date", "open", "high", "low", "close", "volume", "history_index"}
    }
    result.update(_encode_symbol_features(symbol, symbol_feature_symbols or []))
    return result


class RecursiveSymbolFeatureState:
    """Maintain exact latest-row features without rebuilding the full history."""

    _TAIL_ROWS = 51
    _EMA_SPANS = (5, 10, 12, 20, 26)

    def __init__(
        self,
        symbol_rows: List[dict],
        *,
        symbol: str,
        symbol_feature_symbols: Optional[Sequence[str]] = None,
    ):
        frame = rows_to_frame(symbol_rows)
        self._latest = build_latest_symbol_feature_snapshot(
            symbol_rows,
            symbol=symbol,
            symbol_feature_symbols=symbol_feature_symbols,
        )
        close = frame["close"]
        self._ema = {
            span: float(close.ewm(span=span, adjust=False).mean().iloc[-1])
            for span in self._EMA_SPANS
        }
        macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
        self._macd_signal = float(macd.ewm(span=9, adjust=False).mean().iloc[-1])
        self._rows: Deque[dict] = deque(symbol_rows[-self._TAIL_ROWS :], maxlen=self._TAIL_ROWS)
        self._symbol = symbol
        self._symbol_feature_symbols = symbol_feature_symbols or []

    def append(self, row: dict) -> None:
        close = float(row["close"])
        for span in self._EMA_SPANS:
            alpha = 2.0 / (span + 1.0)
            self._ema[span] = (alpha * close) + ((1.0 - alpha) * self._ema[span])
        macd = self._ema[12] - self._ema[26]
        signal_alpha = 2.0 / 10.0
        self._macd_signal = (signal_alpha * macd) + ((1.0 - signal_alpha) * self._macd_signal)
        self._rows.append(row)
        self._latest = None

    def latest_snapshot(self) -> Dict[str, float]:
        if self._latest is not None:
            return dict(self._latest)

        rows = list(self._rows)
        opens = [float(row["open"]) for row in rows]
        highs = [float(row["high"]) for row in rows]
        lows = [float(row["low"]) for row in rows]
        closes = [float(row["close"]) for row in rows]
        volumes = [float(row.get("volume", 0)) for row in rows]
        close = closes[-1]
        previous_close = closes[-2]

        returns = [(closes[index] / closes[index - 1]) - 1 for index in range(1, len(closes))]
        volume_changes = [
            (volumes[index] / volumes[index - 1]) - 1 if volumes[index - 1] else 0.0
            for index in range(1, len(volumes))
        ]
        ranges = [max(high - low, 0.0) for high, low in zip(highs, lows)]
        range_pcts = [value / price for value, price in zip(ranges, closes)]
        true_ranges = [
            max(
                ranges[index],
                abs(highs[index] - closes[index - 1]),
                abs(lows[index] - closes[index - 1]),
            )
            for index in range(1, len(closes))
        ]

        def mean(values: Sequence[float]) -> float:
            return sum(values) / len(values)

        def sample_std(values: Sequence[float]) -> float:
            if min(values) == max(values):
                return 0.0
            average = mean(values)
            return math.sqrt(sum((value - average) ** 2 for value in values) / (len(values) - 1))

        candle_range = ranges[-1]
        upper_body = max(opens[-1], close)
        lower_body = min(opens[-1], close)
        latest: Dict[str, float] = {
            "intraday_return": (close - opens[-1]) / opens[-1],
            "overnight_gap": (opens[-1] - previous_close) / previous_close,
            "range_pct": range_pcts[-1],
            "close_position_in_range": ((close - lows[-1]) / candle_range) if candle_range else 0.5,
            "body_pct": abs(close - opens[-1]) / close,
            "upper_wick_pct": max(highs[-1] - upper_body, 0.0) / close,
            "lower_wick_pct": max(lower_body - lows[-1], 0.0) / close,
            "volume_change_1d": volume_changes[-1],
            "true_range_ratio": true_ranges[-1] / close,
            "atr_ratio_14": mean(true_ranges[-14:]) / close,
        }
        for lag in (1, 2, 5, 10, 20):
            latest[f"return_{lag}d"] = (close / closes[-lag - 1]) - 1
        for window in (5, 10, 20):
            latest[f"volatility_{window}d"] = sample_std(returns[-window:]) * math.sqrt(252)
            latest[f"range_mean_{window}d"] = mean(range_pcts[-window:])
            latest[f"range_std_{window}d"] = sample_std(range_pcts[-window:])
            latest[f"volume_std_{window}d"] = sample_std(volume_changes[-window:])
        for window in (5, 10, 20, 50):
            latest[f"sma_ratio_{window}"] = (close / mean(closes[-window:])) - 1
        for span in (5, 10, 20):
            latest[f"ema_ratio_{span}"] = (close / self._ema[span]) - 1
        for window in (5, 20):
            average_volume = mean(volumes[-window:])
            latest[f"relative_volume_{window}"] = volumes[-1] / average_volume if average_volume else 0.0

        deltas = [closes[index] - closes[index - 1] for index in range(len(closes) - 14, len(closes))]
        average_gain = mean([max(delta, 0.0) for delta in deltas])
        average_loss = mean([max(-delta, 0.0) for delta in deltas])
        latest["rsi_14"] = 50.0 if average_loss == 0 else 100 - (100 / (1 + (average_gain / average_loss)))
        latest["macd_gap"] = (self._ema[12] - self._ema[26]) - self._macd_signal

        rolling_closes = closes[-20:]
        rolling_mean = mean(rolling_closes)
        rolling_std = sample_std(rolling_closes)
        band_width = 4 * rolling_std
        latest["bollinger_position"] = (
            (close - (rolling_mean - (2 * rolling_std))) / band_width
            if band_width
            else math.nan
        )
        latest["day_of_week"] = rows[-1]["date"].weekday()
        latest["month"] = rows[-1]["date"].month

        if not all(math.isfinite(value) for value in latest.values()):
            raise ValueError("Not enough historical data to generate prediction features.")

        result = latest
        result.update(_encode_symbol_features(self._symbol, self._symbol_feature_symbols))
        self._latest = result
        return dict(result)
