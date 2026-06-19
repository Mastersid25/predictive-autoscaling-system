import os
import json
from typing import Dict, Any, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error
from xgboost import XGBRegressor

from preprocess import simulate_metrics, make_supervised, chronological_split


def rmse(y_true, y_pred) -> float:
    return float(np.sqrt(mean_squared_error(y_true, y_pred)))


def safe_mape(y_true, y_pred, eps: float = 1e-6) -> float:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    denom = np.maximum(np.abs(y_true), eps)
    return float(np.mean(np.abs((y_true - y_pred) / denom)))


def train_one_target(
    X: pd.DataFrame,
    y: pd.Series,
    seed: int,
    max_depth: int,
    n_estimators: int,
    learning_rate: float,
    subsample: float,
    colsample_bytree: float,
) -> Tuple[Any, Dict[str, float]]:
    X_train, X_val, X_test, y_train, y_val, y_test = chronological_split(X, y)

    model = XGBRegressor(
        objective="reg:squarederror",
        n_estimators=int(n_estimators),
        max_depth=int(max_depth),
        learning_rate=float(learning_rate),
        subsample=float(subsample),
        colsample_bytree=float(colsample_bytree),
        reg_lambda=1.0,
        reg_alpha=0.0,
        random_state=int(seed),
        n_jobs=max(1, int(os.getenv("N_JOBS", "2"))),
    )

    model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)

    yhat_val = model.predict(X_val)
    yhat_test = model.predict(X_test)

    metrics = {
        "val_mae": float(mean_absolute_error(y_val, yhat_val)),
        "val_rmse": rmse(y_val, yhat_val),
        "test_mae": float(mean_absolute_error(y_test, yhat_test)),
        "test_rmse": rmse(y_test, yhat_test),
        "test_mape": safe_mape(y_test, yhat_test),
    }
    return model, metrics


def main() -> None:
    horizon_minutes = int(os.getenv("HORIZON_MINUTES", "5"))
    lags = int(os.getenv("LAGS", "10"))
    periods = int(os.getenv("SIM_PERIODS", "5760"))
    seed = int(os.getenv("SEED", "7"))

    base_rps = float(os.getenv("SIM_BASE_RPS", "60"))

    max_depth = int(os.getenv("XGB_MAX_DEPTH", "5"))
    n_estimators = int(os.getenv("XGB_N_ESTIMATORS", "450"))
    learning_rate = float(os.getenv("XGB_LEARNING_RATE", "0.05"))
    subsample = float(os.getenv("XGB_SUBSAMPLE", "0.9"))
    colsample_bytree = float(os.getenv("XGB_COLSAMPLE_BYTREE", "0.9"))

    out_path = os.getenv("MODEL_OUT", os.path.join(os.path.dirname(__file__), "model.joblib"))

    df = simulate_metrics(periods=periods, seed=seed, base_rps=base_rps)
    sup = make_supervised(df, horizon_minutes=horizon_minutes, lags=lags)

    models: Dict[str, Any] = {}
    report: Dict[str, Any] = {
        "horizon_minutes": horizon_minutes,
        "lags": lags,
        "rows": int(len(sup.X)),
        "features": int(len(sup.feature_columns)),
        "targets": {},
    }

    for target_name, y in sup.y.items():
        model, metrics = train_one_target(
            X=sup.X,
            y=y,
            seed=seed,
            max_depth=max_depth,
            n_estimators=n_estimators,
            learning_rate=learning_rate,
            subsample=subsample,
            colsample_bytree=colsample_bytree,
        )
        models[target_name] = model
        report["targets"][target_name] = metrics

    artifact = {
        "horizon_minutes": int(horizon_minutes),
        "lags": int(lags),
        "feature_columns": list(sup.feature_columns),
        "models": models,
        "training_report": report,
    }

    joblib.dump(artifact, out_path, compress=3)

    print(json.dumps(report, indent=2, sort_keys=True))
    print(f"Saved model artifact to: {out_path}")


if __name__ == "__main__":
    main()