import logging
from typing import Dict, Optional

import pandas as pd
import requests

logger = logging.getLogger("backend.prometheus_client")


class PrometheusClient:
    def __init__(self, base_url: str, timeout_seconds: int = 8):
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._session = requests.Session()

    def ping(self) -> bool:
        try:
            r = self._session.get(
                f"{self.base_url}/-/ready",
                timeout=self.timeout_seconds,
            )
            return r.status_code == 200
        except Exception as e:
            logger.warning("Prometheus ping failed: %s", e)
            return False

    def query_instant(self, promql: str, ts: Optional[float] = None) -> float:
        params = {"query": promql}
        if ts is not None:
            params["time"] = str(ts)

        r = self._session.get(
            f"{self.base_url}/api/v1/query",
            params=params,
            timeout=self.timeout_seconds,
        )
        r.raise_for_status()

        payload = r.json()
        if payload.get("status") != "success":
            raise RuntimeError(f"Prometheus error: {payload}")

        data = payload.get("data", {})
        result = data.get("result", [])
        if not result:
            return 0.0

        total = 0.0
        for series in result:
            value = series.get("value")
            if value and len(value) == 2:
                try:
                    total += float(value[1])
                except Exception:
                    continue

        return float(total)

    def query_range(
        self,
        promql: str,
        start_ts: float,
        end_ts: float,
        step_seconds: int = 60,
    ) -> pd.DataFrame:
        params = {
            "query": promql,
            "start": str(start_ts),
            "end": str(end_ts),
            "step": str(step_seconds),
        }

        r = self._session.get(
            f"{self.base_url}/api/v1/query_range",
            params=params,
            timeout=self.timeout_seconds,
        )
        r.raise_for_status()

        payload = r.json()
        if payload.get("status") != "success":
            raise RuntimeError(f"Prometheus error: {payload}")

        data = payload.get("data", {})
        result = data.get("result", [])
        if not result:
            return pd.DataFrame(columns=["ts", "value"])

        acc: Dict[float, float] = {}
        for series in result:
            values = series.get("values", [])
            for ts_str, v_str in values:
                try:
                    ts = float(ts_str)
                    v = float(v_str)
                except Exception:
                    continue
                acc[ts] = acc.get(ts, 0.0) + v

        rows = [
            {"ts": pd.to_datetime(ts, unit="s", utc=True), "value": v}
            for ts, v in sorted(acc.items())
        ]
        return pd.DataFrame(rows)

    def query_range_multi(
        self,
        queries: Dict[str, str],
        start_ts: float,
        end_ts: float,
        step_seconds: int = 60,
    ) -> pd.DataFrame:
        merged: Optional[pd.DataFrame] = None

        for name, q in queries.items():
            df = self.query_range(
                q,
                start_ts=start_ts,
                end_ts=end_ts,
                step_seconds=step_seconds,
            )
            df = df.rename(columns={"value": name})
            df = df[["ts", name]]
            merged = df if merged is None else pd.merge(merged, df, on="ts", how="outer")

        if merged is None:
            return pd.DataFrame()

        merged = merged.sort_values("ts")
        for col in merged.columns:
            if col != "ts":
                merged[col] = pd.to_numeric(merged[col], errors="coerce")

        merged = merged.interpolate(method="linear").ffill().bfill()
        return merged

    # ============================================================
    # 🔥 NEW METHOD (FOR ML AUTOSCALING)
    # ============================================================

    def get_requests_per_minute(self) -> int:
        """
        Returns total HTTP requests per minute across all endpoints.
        Uses Prometheus rate() over 1 minute.
        """
        promql = 'sum(rate(http_requests_total[1m]))'
        try:
            rps = self.query_instant(promql)
            rpm = rps * 60.0
            return int(rpm)
        except Exception as e:
            logger.error("Failed to fetch requests per minute: %s", e)
            return 0
