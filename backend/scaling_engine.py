import os
import json
import time
import math
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Dict, Any

logger = logging.getLogger("backend.scaling_engine")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, v))


@dataclass(frozen=True)
class ScalingConfig:
    mode: str
    target_namespace: str
    target_deployment: str

    min_replicas: int
    max_replicas: int

    cooldown_seconds: int
    emergency_scale_up_delta: int

    max_step_up: int
    max_step_down: int

    target_cpu_utilization: float
    target_memory_utilization: float

    rps_per_replica: float
    decision_ema_alpha: float

    state_path: str

    @staticmethod
    def from_env() -> "ScalingConfig":
        return ScalingConfig(
            mode=os.getenv("SCALING_MODE", "actuate").strip().lower(),  # "actuate" | "observe"
            target_namespace=os.getenv("TARGET_NAMESPACE", "default").strip(),
            target_deployment=os.getenv("TARGET_DEPLOYMENT", "autoscaling-app").strip(),
            min_replicas=int(os.getenv("MIN_REPLICAS", "1")),
            max_replicas=int(os.getenv("MAX_REPLICAS", "20")),
            cooldown_seconds=int(os.getenv("COOLDOWN_SECONDS", "90")),
            emergency_scale_up_delta=int(os.getenv("EMERGENCY_SCALE_UP_DELTA", "2")),
            max_step_up=int(os.getenv("MAX_STEP_UP", "4")),
            max_step_down=int(os.getenv("MAX_STEP_DOWN", "2")),
            target_cpu_utilization=float(os.getenv("TARGET_CPU_UTILIZATION", "0.65")),
            target_memory_utilization=float(os.getenv("TARGET_MEMORY_UTILIZATION", "0.75")),
            rps_per_replica=float(os.getenv("RPS_PER_REPLICA", "25")),
            decision_ema_alpha=float(os.getenv("DECISION_EMA_ALPHA", "0.55")),
            state_path=os.getenv("SCALING_STATE_PATH", "/tmp/scaling_state.json"),
        )


class KubernetesScaler:
    def __init__(self, namespace: str, deployment: str):
        self.namespace = namespace
        self.deployment = deployment
        self._api = None

    def _load(self):
        if self._api is not None:
            return

        try:
            from kubernetes import client, config
        except Exception as e:
            raise RuntimeError("kubernetes python client not installed") from e

        try:
            config.load_incluster_config()
            logger.info("Loaded in-cluster Kubernetes config")
        except Exception:
            config.load_kube_config()
            logger.info("Loaded local kubeconfig")

        self._api = client.AppsV1Api()

    def get_replicas(self) -> int:
        self._load()
        scale = self._api.read_namespaced_deployment_scale(
            name=self.deployment,
            namespace=self.namespace,
        )
        return int(scale.spec.replicas or 0)

    def set_replicas(self, replicas: int) -> int:
        self._load()
        body = {"spec": {"replicas": int(replicas)}}
        scale = self._api.patch_namespaced_deployment_scale(
            name=self.deployment,
            namespace=self.namespace,
            body=body,
        )
        return int(scale.spec.replicas or replicas)


class ScalingEngine:
    def __init__(self, cfg: ScalingConfig):
        self.cfg = cfg
        self.scaler = KubernetesScaler(cfg.target_namespace, cfg.target_deployment)
        self._state = self._load_state()

    def _default_state(self) -> Dict[str, Any]:
        return {
            "last_scale_time": None,
            "cooldown_until_epoch": 0,
            "last_applied_replicas": 0,
            "ema_desired": None,
            "last_reason": "none",
        }

    def _load_state(self) -> Dict[str, Any]:
        try:
            with open(self.cfg.state_path, "r", encoding="utf-8") as f:
                s = json.load(f)
            for k, v in self._default_state().items():
                s.setdefault(k, v)
            return s
        except Exception:
            return self._default_state()

    def _save_state(self) -> None:
        tmp = f"{self.cfg.state_path}.tmp"
        os.makedirs(os.path.dirname(self.cfg.state_path) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._state, f, indent=2, sort_keys=True)
        os.replace(tmp, self.cfg.state_path)

    def get_current_replicas_safe(self) -> int:
        try:
            return int(self.scaler.get_replicas())
        except Exception as e:
            logger.warning("Failed to read replicas from Kubernetes API: %s", e)
            return int(self._state.get("last_applied_replicas") or self.cfg.min_replicas)

    def compute_desired_replicas(
        self,
        predicted_rps: float,
        predicted_cpu_utilization: float,
        predicted_memory_utilization: float,
        current_replicas: int,
    ) -> int:
        current_replicas = max(1, int(current_replicas))

        rps = max(0.0, float(predicted_rps))
        cpu_u = max(0.0, float(predicted_cpu_utilization))
        mem_u = max(0.0, float(predicted_memory_utilization))

        desired_by_rps = int(math.ceil(rps / max(1e-6, self.cfg.rps_per_replica)))
        desired_by_cpu = int(math.ceil(current_replicas * (cpu_u / max(1e-6, self.cfg.target_cpu_utilization))))
        desired_by_mem = int(
            math.ceil(current_replicas * (mem_u / max(1e-6, self.cfg.target_memory_utilization)))
        )

        raw_desired = max(desired_by_rps, desired_by_cpu, desired_by_mem, self.cfg.min_replicas)
        raw_desired = clamp(raw_desired, self.cfg.min_replicas, self.cfg.max_replicas)

        prev_ema = self._state.get("ema_desired")
        if prev_ema is None:
            ema = float(raw_desired)
        else:
            alpha = float(self.cfg.decision_ema_alpha)
            ema = alpha * float(raw_desired) + (1.0 - alpha) * float(prev_ema)

        self._state["ema_desired"] = float(ema)
        desired = int(round(ema))
        desired = clamp(desired, self.cfg.min_replicas, self.cfg.max_replicas)
        self._save_state()

        return desired

    def _apply_step_limits(self, current: int, desired: int) -> int:
        if desired > current:
            return min(desired, current + max(1, self.cfg.max_step_up))
        if desired < current:
            return max(desired, current - max(1, self.cfg.max_step_down))
        return desired

    def _cooldown_remaining(self) -> int:
        now = int(time.time())
        until = int(self._state.get("cooldown_until_epoch") or 0)
        return max(0, until - now)

    def status(self) -> Dict[str, Any]:
        current = self.get_current_replicas_safe()
        desired = int(round(self._state.get("ema_desired") or current))
        desired = clamp(desired, self.cfg.min_replicas, self.cfg.max_replicas)
        return {
            "mode": self.cfg.mode,
            "target_namespace": self.cfg.target_namespace,
            "target_deployment": self.cfg.target_deployment,
            "current_replicas": int(current),
            "desired_replicas": int(desired),
            "applied_replicas": int(self._state.get("last_applied_replicas") or current),
            "reason": str(self._state.get("last_reason") or "none"),
            "last_scale_time": self._state.get("last_scale_time"),
            "cooldown_remaining_seconds": int(self._cooldown_remaining()),
            "min_replicas": int(self.cfg.min_replicas),
            "max_replicas": int(self.cfg.max_replicas),
            "target_cpu_utilization": float(self.cfg.target_cpu_utilization),
        }

    def actuate_once(self, desired_replicas: int, reason: str) -> Dict[str, Any]:
        current = self.get_current_replicas_safe()
        desired = clamp(int(desired_replicas), self.cfg.min_replicas, self.cfg.max_replicas)

        desired = self._apply_step_limits(current=current, desired=desired)

        cooldown_remaining = self._cooldown_remaining()
        emergency_up = desired >= (current + int(self.cfg.emergency_scale_up_delta))

        if cooldown_remaining > 0 and not emergency_up:
            self._state["last_reason"] = f"cooldown_active({cooldown_remaining}s): skipped; {reason}"
            self._save_state()
            return self.status()

        if desired == current:
            self._state["last_reason"] = f"no_change: {reason}"
            self._save_state()
            return self.status()

        applied = current
        if self.cfg.mode == "observe":
            applied = current
            self._state["last_reason"] = f"observe_mode: would_scale {current}->{desired}; {reason}"
        else:
            try:
                applied = int(self.scaler.set_replicas(desired))
                self._state["last_reason"] = f"scaled {current}->{applied}; {reason}"
                self._state["last_scale_time"] = utc_now_iso()
                self._state["cooldown_until_epoch"] = int(time.time()) + int(self.cfg.cooldown_seconds)
                self._state["last_applied_replicas"] = int(applied)
            except Exception as e:
                self._state["last_reason"] = f"scale_failed: {e}; {reason}"

        self._save_state()
        return self.status()