import os
import logging
import time
import threading
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Deque
from collections import deque

import pandas as pd

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST

from predictor import DemandPredictor
from scaling_engine import ScalingEngine, ScalingConfig
from prom_client import PrometheusClient


# -------------------------------------------------
# Logging
# -------------------------------------------------

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger("backend.main")


# -------------------------------------------------
# Prometheus Metric
# -------------------------------------------------

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "Total HTTP requests"
)


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


# -------------------------------------------------
# API Models
# -------------------------------------------------

class HealthResponse(BaseModel):
    status: str
    time: str
    role: str
    prometheus_url: Optional[str]
    model_loaded: bool
    model_horizon_minutes: Optional[int]
    target: Dict[str, Any]


class CurrentMetricsResponse(BaseModel):
    timestamp: str
    rps: float
    cpu_utilization: float
    memory_utilization: float
    replicas: int


class PredictionResponse(BaseModel):
    generated_at: str
    horizon_minutes: int
    predicted_rps: float
    predicted_cpu_utilization: float
    predicted_memory_utilization: float
    recommended_replicas: int


class ScalingStatusResponse(BaseModel):
    mode: str
    target_namespace: str
    target_deployment: str
    current_replicas: int
    desired_replicas: int
    applied_replicas: int
    reason: str
    last_scale_time: Optional[str]
    cooldown_remaining_seconds: int
    min_replicas: int
    max_replicas: int
    target_cpu_utilization: float


# -------------------------------------------------
# App Builder
# -------------------------------------------------

def build_app():

    role = os.getenv("ROLE", "control").lower()
    scaling_mode = os.getenv("SCALING_MODE", "observe").lower()
    interval = int(os.getenv("AUTO_ACTUATE_INTERVAL_SECONDS", "30"))

    app = FastAPI(
        title="Predictive Auto Scaling Backend",
        version="1.0.0"
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def count_requests(request: Request, call_next):
        HTTP_REQUESTS.inc()
        return await call_next(request)

    model_path = os.getenv("MODEL_PATH", "/app/model.joblib")
    prometheus_url = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")

    predictor = DemandPredictor(model_path)
    scaling_cfg = ScalingConfig.from_env()
    scaling_engine = ScalingEngine(scaling_cfg)
    prom = PrometheusClient(prometheus_url)

    metric_buffer: Deque[Dict[str, float]] = deque(maxlen=20)

    # -------------------------------------------------
    # Metrics
    # -------------------------------------------------

    def get_current_metrics():

        ts = utc_now_iso()

        try:
            rps = float(prom.query_instant("sum(rate(http_requests_total[1m]))"))
        except Exception:
            rps = 0.0

        cpu = min(1.0, rps * 0.01)
        mem = min(1.0, rps * 0.008)

        replicas = scaling_engine.get_current_replicas_safe()

        metric_buffer.append({
            "ts": datetime.now(timezone.utc),
            "rps": rps,
            "cpu_utilization": cpu,
            "memory_utilization": mem,
        })

        return {
            "timestamp": ts,
            "rps": rps,
            "cpu_utilization": cpu,
            "memory_utilization": mem,
            "replicas": replicas,
        }

    def get_prediction():

        df = pd.DataFrame(list(metric_buffer))

        if len(df) < 3:
            return {
                "predicted_rps": 0.0,
                "predicted_cpu_utilization": 0.0,
                "predicted_memory_utilization": 0.0,
            }

        try:
            return predictor.predict_next(df)
        except Exception as e:
            logger.error("Prediction failed: %s", e)
            last = df.iloc[-1]
            return {
                "predicted_rps": float(last["rps"]),
                "predicted_cpu_utilization": float(last["cpu_utilization"]),
                "predicted_memory_utilization": float(last["memory_utilization"]),
            }

    # -------------------------------------------------
    # AUTO SCALING LOOP
    # -------------------------------------------------

    def autoscaling_loop():
        logger.info("Starting autoscaling loop (mode=%s)", scaling_mode)

        while True:
            try:
                get_current_metrics()
                pred = get_prediction()

                current = scaling_engine.get_current_replicas_safe()
                desired = scaling_engine.compute_desired_replicas(
                    pred["predicted_rps"],
                    pred["predicted_cpu_utilization"],
                    pred["predicted_memory_utilization"],
                    current,
                )

                if scaling_mode == "auto":
                    scaling_engine.actuate_once(
                        desired_replicas=int(desired),
                        reason="auto-scaling-loop"
                    )

            except Exception as e:
                logger.error("Autoscaling loop error: %s", e)

            time.sleep(interval)

    @app.on_event("startup")
    def start_autoscaler():
        if role == "control":
            thread = threading.Thread(target=autoscaling_loop, daemon=True)
            thread.start()

    # -------------------------------------------------
    # ROUTES
    # -------------------------------------------------

    @app.get("/metrics")
    def prometheus_metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/api/health", response_model=HealthResponse)
    def health():
        return {
            "status": "ok",
            "time": utc_now_iso(),
            "role": role,
            "prometheus_url": prometheus_url,
            "model_loaded": predictor.is_loaded(),
            "model_horizon_minutes": predictor.horizon_minutes,
            "target": {
                "namespace": scaling_cfg.target_namespace,
                "deployment": scaling_cfg.target_deployment,
                "metrics": "prometheus"
            }
        }

    @app.get("/api/metrics/current", response_model=CurrentMetricsResponse)
    def metrics():
        return get_current_metrics()

    @app.get("/api/predictions/next", response_model=PredictionResponse)
    def predict():

        if not metric_buffer:
            get_current_metrics()

        pred = get_prediction()

        current_replicas = scaling_engine.get_current_replicas_safe()

        desired = scaling_engine.compute_desired_replicas(
            pred["predicted_rps"],
            pred["predicted_cpu_utilization"],
            pred["predicted_memory_utilization"],
            current_replicas,
        )

        return {
            "generated_at": utc_now_iso(),
            "horizon_minutes": predictor.horizon_minutes or 5,
            "predicted_rps": pred["predicted_rps"],
            "predicted_cpu_utilization": pred["predicted_cpu_utilization"],
            "predicted_memory_utilization": pred["predicted_memory_utilization"],
            "recommended_replicas": desired,
        }

    @app.get("/api/scaling/status", response_model=ScalingStatusResponse)
    def scaling_status():
        return scaling_engine.status()

    @app.post("/api/scaling/actuate", response_model=ScalingStatusResponse)
    def actuate():

        get_current_metrics()
        pred = get_prediction()

        desired = scaling_engine.compute_desired_replicas(
            pred["predicted_rps"],
            pred["predicted_cpu_utilization"],
            pred["predicted_memory_utilization"],
            scaling_engine.get_current_replicas_safe(),
        )

        return scaling_engine.actuate_once(
            desired_replicas=int(desired),
            reason="manual-actuation"
        )

    return app


app = build_app()
