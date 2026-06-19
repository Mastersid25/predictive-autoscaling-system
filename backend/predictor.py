import os
import logging
from dataclasses import dataclass
from typing import Dict, Any, Optional, List

import joblib
import numpy as np
import pandas as pd

logger = logging.getLogger("backend.predictor")


@dataclass
class ModelArtifact:
    horizon_minutes: int
    feature_columns: List[str]
    models: Dict[str, Any]
    lags: int


class DemandPredictor:
    def __init__(self, model_path: str):
        self.model_path = model_path
        self._artifact: Optional[ModelArtifact] = None
        self._load_model_if_present()

    @property
    def horizon_minutes(self) -> Optional[int]:
        return self._artifact.horizon_minutes if self._artifact else None

    def is_loaded(self) -> bool:
        return self._artifact is not None

    def _load_model_if_present(self) -> None:
        if not os.path.exists(self.model_path):
            logger.warning("Model file not found at %s. Predictor will use naive fallback.", self.model_path)
            self._artifact = None
            return

        obj = joblib.load(self.model_path)
        if not isinstance(obj, dict):
            raise RuntimeError("Invalid model artifact format: expected dict")

        horizon = int(obj.get("horizon_minutes", 5))
        feature_columns = obj.get("feature_columns", [])
        models = obj.get("models", {})
        lags = int(obj.get("lags", 10))

        if not feature_columns or not models:
            raise RuntimeError("Model artifact missing required keys: feature_columns/models")

        self._artifact = ModelArtifact(
            horizon_minutes=horizon,
            feature_columns=list(feature_columns),
            models=dict(models),
            lags=lags,
        )
        logger.info(
            "Loaded model artifact: horizon=%sm, features=%s, models=%s",
            horizon,
            len(feature_columns),
            list(models.keys()),
        )

    def _ensure_regular_timeseries(self, df: pd.DataFrame) -> pd.DataFrame:
        work = df.copy()
        if "ts" in work.columns:
            work["ts"] = pd.to_datetime(work["ts"], utc=True)
            work = work.set_index("ts")
        work.index = pd.to_datetime(work.index, utc=True)
        work = work.sort_index()

        work = work.resample("1min").mean()

        for col in ["rps", "cpu_utilization", "memory_utilization"]:
            if col in work.columns:
                work[col] = pd.to_numeric(work[col], errors="coerce")

        work = work.interpolate(method="time", limit=5)
        work = work.ffill().bfill()
        return work

    def _build_features(self, ts_df: pd.DataFrame, lags: int) -> pd.DataFrame:
        df = ts_df.copy()

        for base in ["rps", "cpu_utilization", "memory_utilization"]:
            if base not in df.columns:
                df[base] = 0.0

        for base in ["rps", "cpu_utilization", "memory_utilization"]:
            for i in range(1, lags + 1):
                df[f"{base}_lag_{i}"] = df[base].shift(i)

            for w in (3, 5, 10):
                df[f"{base}_roll_mean_{w}"] = df[base].rolling(window=w, min_periods=1).mean()
                df[f"{base}_roll_std_{w}"] = df[base].rolling(window=w, min_periods=2).std().fillna(0.0)

            df[f"{base}_diff_1"] = df[base].diff().fillna(0.0)

        # time features (UTC)
        idx = df.index
        minute = idx.minute + idx.hour * 60
        df["tod_sin"] = np.sin(2 * np.pi * minute / (24 * 60))
        df["tod_cos"] = np.cos(2 * np.pi * minute / (24 * 60))
        df["dow"] = idx.dayofweek.astype(float)

        df = df.dropna()
        return df

    def _naive_predict(self, ts_df: pd.DataFrame) -> Dict[str, float]:
        last = ts_df.iloc[-1] if len(ts_df) else None
        if last is None:
            return {"predicted_rps": 0.0, "predicted_cpu_utilization": 0.0, "predicted_memory_utilization": 0.0}
        return {
            "predicted_rps": float(max(0.0, last.get("rps", 0.0))),
            "predicted_cpu_utilization": float(max(0.0, last.get("cpu_utilization", 0.0))),
            "predicted_memory_utilization": float(max(0.0, last.get("memory_utilization", 0.0))),
        }

    def predict_next(self, df: pd.DataFrame) -> Dict[str, float]:
        ts_df = self._ensure_regular_timeseries(df)

        if len(ts_df) < 5:
            return self._naive_predict(ts_df)

        if self._artifact is None:
            return self._naive_predict(ts_df)

        feat_df = self._build_features(ts_df, lags=self._artifact.lags)
        if feat_df.empty:
            return self._naive_predict(ts_df)

        last_row = feat_df.iloc[-1:]
        X = last_row.reindex(columns=self._artifact.feature_columns, fill_value=0.0)

        out: Dict[str, float] = {}
        for key, model in self._artifact.models.items():
            try:
                yhat = float(model.predict(X)[0])
            except Exception as e:
                logger.warning("Prediction failed for model '%s': %s", key, e)
                yhat = float(last_row.get(key.replace("predicted_", ""), 0.0).iloc[0])

            yhat = float(max(0.0, yhat))
            out[key] = yhat

        out.setdefault("predicted_rps", float(max(0.0, ts_df["rps"].iloc[-1])))
        out.setdefault("predicted_cpu_utilization", float(max(0.0, ts_df["cpu_utilization"].iloc[-1])))
        out.setdefault("predicted_memory_utilization", float(max(0.0, ts_df["memory_utilization"].iloc[-1])))

        return out