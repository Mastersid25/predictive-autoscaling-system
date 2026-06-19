import math
from dataclasses import dataclass
from typing import Dict, Tuple, List, Optional

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SupervisedData:
    X: pd.DataFrame
    y: Dict[str, pd.Series]
    feature_columns: List[str]
    horizon_minutes: int
    lags: int


def _seasonal_daily_component(minute_of_day: np.ndarray) -> np.ndarray:
    x = 2.0 * np.pi * (minute_of_day / (24.0 * 60.0))
    return 0.65 + 0.35 * np.sin(x - (np.pi / 3.0))


def _bursty_component(n: int, rng: np.random.Generator) -> np.ndarray:
    burst = np.zeros(n, dtype=float)
    events = max(3, n // 400)
    for _ in range(events):
        center = int(rng.integers(0, n))
        width = int(rng.integers(10, 60))
        amp = float(rng.uniform(0.6, 2.0))
        left = max(0, center - width)
        right = min(n, center + width)
        x = np.linspace(-2.0, 2.0, right - left, dtype=float)
        burst[left:right] += amp * np.exp(-(x * x))
    return burst


def simulate_metrics(
    start: str = "2026-01-01T00:00:00Z",
    periods: int = 2880,
    freq: str = "1min",
    seed: int = 7,
    base_rps: float = 60.0,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start=pd.Timestamp(start), periods=periods, freq=freq, tz="UTC")
    n = len(idx)

    minute_of_day = (idx.hour * 60 + idx.minute).to_numpy(dtype=float)
    daily = _seasonal_daily_component(minute_of_day)

    dow = idx.dayofweek.to_numpy(dtype=float)
    weekend_factor = np.where(dow >= 5, 0.85, 1.0)

    noise = rng.normal(loc=0.0, scale=0.08, size=n)
    burst = _bursty_component(n, rng=rng)

    rps = base_rps * daily * weekend_factor * (1.0 + noise) * (1.0 + 0.8 * burst)
    rps = np.clip(rps, 0.0, None)

    cpu = 0.12 + 0.75 * (1.0 - np.exp(-rps / 120.0)) + rng.normal(0.0, 0.03, n)
    mem = 0.18 + 0.62 * (1.0 - np.exp(-rps / 150.0)) + rng.normal(0.0, 0.025, n)

    cpu = np.clip(cpu, 0.0, 1.4)
    mem = np.clip(mem, 0.0, 1.4)

    df = pd.DataFrame(
        {
            "ts": idx,
            "rps": rps.astype(float),
            "cpu_utilization": cpu.astype(float),
            "memory_utilization": mem.astype(float),
        }
    )
    return df


def ensure_regular_1min(df: pd.DataFrame) -> pd.DataFrame:
    work = df.copy()
    if "ts" in work.columns:
        work["ts"] = pd.to_datetime(work["ts"], utc=True)
        work = work.set_index("ts")
    work.index = pd.to_datetime(work.index, utc=True)
    work = work.sort_index()

    work = work.resample("1min").mean()

    for col in ["rps", "cpu_utilization", "memory_utilization"]:
        if col not in work.columns:
            work[col] = 0.0
        work[col] = pd.to_numeric(work[col], errors="coerce")

    work = work.interpolate(method="time", limit=5).ffill().bfill()
    return work


def build_features(ts_df: pd.DataFrame, lags: int = 10) -> pd.DataFrame:
    df = ts_df.copy()

    for base in ["rps", "cpu_utilization", "memory_utilization"]:
        for i in range(1, lags + 1):
            df[f"{base}_lag_{i}"] = df[base].shift(i)

        for w in (3, 5, 10):
            df[f"{base}_roll_mean_{w}"] = df[base].rolling(window=w, min_periods=1).mean()
            df[f"{base}_roll_std_{w}"] = df[base].rolling(window=w, min_periods=2).std().fillna(0.0)

        df[f"{base}_diff_1"] = df[base].diff().fillna(0.0)

    idx = df.index
    minute = (idx.hour * 60 + idx.minute).astype(float)
    df["tod_sin"] = np.sin(2.0 * np.pi * minute / (24.0 * 60.0))
    df["tod_cos"] = np.cos(2.0 * np.pi * minute / (24.0 * 60.0))
    df["dow"] = idx.dayofweek.astype(float)

    df = df.dropna()
    return df


def make_supervised(
    raw_df: pd.DataFrame,
    horizon_minutes: int = 5,
    lags: int = 10,
) -> SupervisedData:
    ts_df = ensure_regular_1min(raw_df)

    feat = build_features(ts_df, lags=lags)

    y_rps = ts_df["rps"].shift(-horizon_minutes).reindex(feat.index)
    y_cpu = ts_df["cpu_utilization"].shift(-horizon_minutes).reindex(feat.index)
    y_mem = ts_df["memory_utilization"].shift(-horizon_minutes).reindex(feat.index)

    aligned = feat.copy()
    aligned["y_rps"] = y_rps
    aligned["y_cpu"] = y_cpu
    aligned["y_mem"] = y_mem
    aligned = aligned.dropna()

    X = aligned.drop(columns=["y_rps", "y_cpu", "y_mem"])
    y = {
        "predicted_rps": aligned["y_rps"],
        "predicted_cpu_utilization": aligned["y_cpu"],
        "predicted_memory_utilization": aligned["y_mem"],
    }

    return SupervisedData(
        X=X,
        y=y,
        feature_columns=list(X.columns),
        horizon_minutes=int(horizon_minutes),
        lags=int(lags),
    )


def chronological_split(
    X: pd.DataFrame,
    y: pd.Series,
    train_frac: float = 0.75,
    val_frac: float = 0.10,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series, pd.Series, pd.Series]:
    n = len(X)
    if n < 20:
        raise ValueError("Not enough rows for split")

    train_end = int(math.floor(n * train_frac))
    val_end = int(math.floor(n * (train_frac + val_frac)))
    train_end = max(10, min(train_end, n - 10))
    val_end = max(train_end + 5, min(val_end, n - 5))

    X_train = X.iloc[:train_end].copy()
    X_val = X.iloc[train_end:val_end].copy()
    X_test = X.iloc[val_end:].copy()

    y_train = y.iloc[:train_end].copy()
    y_val = y.iloc[train_end:val_end].copy()
    y_test = y.iloc[val_end:].copy()

    return X_train, X_val, X_test, y_train, y_val, y_test