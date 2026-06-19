import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  API_BASE,
  fetchCurrentMetrics,
  fetchHealth,
  fetchPrediction,
  fetchScalingStatus,
  requestScaleNow
} from "./api.js";

function formatTs(ts) {
  if (!ts) return "—";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts);
  return d.toLocaleString();
}

function num(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  return Number(v).toFixed(digits);
}

function Pill({ tone = "neutral", children }) {
  const styles = {
    display: "inline-flex",
    alignItems: "center",
    padding: "4px 10px",
    borderRadius: 999,
    fontSize: 12,
    border: "1px solid rgba(255,255,255,0.12)",
    background:
      tone === "good"
        ? "rgba(34,197,94,0.15)"
        : tone === "warn"
        ? "rgba(234,179,8,0.15)"
        : tone === "bad"
        ? "rgba(239,68,68,0.15)"
        : "rgba(148,163,184,0.12)",
    color:
      tone === "good"
        ? "#86efac"
        : tone === "warn"
        ? "#fde047"
        : tone === "bad"
        ? "#fca5a5"
        : "#e5e7eb"
  };

  return <span style={styles}>{children}</span>;
}

function Card({ title, right, children }) {
  return (
    <div
      style={{
        background: "rgba(255,255,255,0.04)",
        border: "1px solid rgba(255,255,255,0.08)",
        borderRadius: 14,
        padding: 16
      }}
    >
      <div style={{ display: "flex", alignItems: "center", marginBottom: 10 }}>
        <div style={{ fontSize: 14, fontWeight: 700, letterSpacing: 0.3 }}>
          {title}
        </div>
        <div style={{ marginLeft: "auto" }}>{right}</div>
      </div>
      {children}
    </div>
  );
}

function KV({ k, v }) {
  return (
    <div style={{ display: "flex", gap: 10, padding: "6px 0" }}>
      <div style={{ width: 180, color: "rgba(229,231,235,0.75)" }}>{k}</div>
      <div style={{ fontWeight: 600 }}>{v}</div>
    </div>
  );
}

export default function Dashboard() {
  const [health, setHealth] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [pred, setPred] = useState(null);
  const [scaling, setScaling] = useState(null);
  const [err, setErr] = useState(null);
  const [loading, setLoading] = useState(true);

  const lastRefreshAt = useRef(null);

  const statusTone = useMemo(() => {
    if (err) return "bad";
    if (!health) return "warn";
    if (health.status === "ok") return "good";
    return "warn";
  }, [health, err]);

  async function refreshAll() {
    try {
      setErr(null);
      const [h, m, p, s] = await Promise.all([
        fetchHealth(),
        fetchCurrentMetrics(),
        fetchPrediction(),
        fetchScalingStatus()
      ]);
      setHealth(h);
      setMetrics(m);
      setPred(p);
      setScaling(s);
      lastRefreshAt.current = new Date().toISOString();
    } catch (e) {
      const msg =
        e?.response?.data?.detail ||
        e?.message ||
        "Failed to reach backend API";
      setErr(String(msg));
    } finally {
      setLoading(false);
    }
  }

  async function scaleNow() {
    try {
      setErr(null);
      await requestScaleNow();
      await refreshAll();
    } catch (e) {
      const msg =
        e?.response?.data?.detail || e?.message || "Scale actuation failed";
      setErr(String(msg));
    }
  }

  useEffect(() => {
    refreshAll();
    const t = setInterval(refreshAll, 5000);
    return () => clearInterval(t);
  }, []);

  return (
    <div style={{ maxWidth: 1100, margin: "0 auto", padding: 18 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <div style={{ fontSize: 18, fontWeight: 800 }}>
          Predictive Auto-Scaling Dashboard
        </div>
        <Pill tone={statusTone}>
          {err ? "API ERROR" : health?.status === "ok" ? "API OK" : "API ?"}
        </Pill>
        <div style={{ marginLeft: "auto", display: "flex", gap: 10 }}>
          <button
            onClick={refreshAll}
            style={{
              background: "rgba(255,255,255,0.08)",
              color: "#e5e7eb",
              border: "1px solid rgba(255,255,255,0.12)",
              borderRadius: 10,
              padding: "8px 12px",
              cursor: "pointer",
              fontWeight: 700
            }}
          >
            Refresh
          </button>
          <button
            onClick={scaleNow}
            style={{
              background: "rgba(59,130,246,0.18)",
              color: "#dbeafe",
              border: "1px solid rgba(59,130,246,0.35)",
              borderRadius: 10,
              padding: "8px 12px",
              cursor: "pointer",
              fontWeight: 800
            }}
          >
            Actuate Scaling Now
          </button>
        </div>
      </div>

      <div style={{ marginTop: 8, color: "rgba(229,231,235,0.7)" }}>
        API Base: <span style={{ color: "#e5e7eb", fontWeight: 700 }}>{API_BASE}</span>
        <span style={{ marginLeft: 14 }}>
          Last refresh:{" "}
          <span style={{ color: "#e5e7eb", fontWeight: 700 }}>
            {lastRefreshAt.current ? formatTs(lastRefreshAt.current) : "—"}
          </span>
        </span>
      </div>

      {err && (
        <div
          style={{
            marginTop: 14,
            padding: 12,
            borderRadius: 12,
            border: "1px solid rgba(239,68,68,0.4)",
            background: "rgba(239,68,68,0.12)",
            color: "#fee2e2",
            fontWeight: 700
          }}
        >
          {err}
        </div>
      )}

      <div
        style={{
          marginTop: 16,
          display: "grid",
          gridTemplateColumns: "repeat(12, 1fr)",
          gap: 14
        }}
      >
        <div style={{ gridColumn: "span 6" }}>
          <Card
            title="Current Metrics (from Prometheus)"
            right={<Pill tone={metrics ? "good" : "warn"}>{metrics ? "LIVE" : "—"}</Pill>}
          >
            <KV k="Timestamp" v={formatTs(metrics?.timestamp)} />
            <KV k="Requests/sec (RPS)" v={num(metrics?.rps, 2)} />
            <KV k="CPU utilization" v={metrics?.cpu_utilization != null ? `${num(metrics.cpu_utilization * 100, 1)}%` : "—"} />
            <KV k="Memory utilization" v={metrics?.memory_utilization != null ? `${num(metrics.memory_utilization * 100, 1)}%` : "—"} />
            <KV k="Observed replicas" v={metrics?.replicas ?? "—"} />
            <div style={{ marginTop: 8, color: "rgba(229,231,235,0.65)", fontSize: 12 }}>
              Metrics refresh every 5s. Backend uses a time window for prediction.
            </div>
          </Card>
        </div>

        <div style={{ gridColumn: "span 6" }}>
          <Card
            title="Prediction (5–10 minutes ahead)"
            right={
              <Pill tone={pred?.recommended_replicas > (metrics?.replicas ?? 0) ? "warn" : "neutral"}>
                horizon: {pred?.horizon_minutes ?? "—"}m
              </Pill>
            }
          >
            <KV k="Generated at" v={formatTs(pred?.generated_at)} />
            <KV k="Predicted RPS" v={num(pred?.predicted_rps, 2)} />
            <KV k="Predicted CPU util" v={pred?.predicted_cpu_utilization != null ? `${num(pred.predicted_cpu_utilization * 100, 1)}%` : "—"} />
            <KV k="Predicted Mem util" v={pred?.predicted_memory_utilization != null ? `${num(pred.predicted_memory_utilization * 100, 1)}%` : "—"} />
            <KV k="Recommended replicas" v={pred?.recommended_replicas ?? "—"} />
            <div style={{ marginTop: 8, color: "rgba(229,231,235,0.65)", fontSize: 12 }}>
              Recommendation is computed by backend scaling policy + safety limits.
            </div>
          </Card>
        </div>

        <div style={{ gridColumn: "span 12" }}>
          <Card
            title="Scaling Engine Status"
            right={
              <Pill tone={scaling?.cooldown_remaining_seconds > 0 ? "warn" : "good"}>
                cooldown: {scaling?.cooldown_remaining_seconds ?? "—"}s
              </Pill>
            }
          >
            <div style={{ display: "grid", gridTemplateColumns: "repeat(12, 1fr)", gap: 12 }}>
              <div style={{ gridColumn: "span 6" }}>
                <KV k="Mode" v={scaling?.mode ?? "—"} />
                <KV k="Current replicas" v={scaling?.current_replicas ?? "—"} />
                <KV k="Desired replicas" v={scaling?.desired_replicas ?? "—"} />
                <KV k="Applied replicas" v={scaling?.applied_replicas ?? "—"} />
              </div>
              <div style={{ gridColumn: "span 6" }}>
                <KV k="Last scale time" v={formatTs(scaling?.last_scale_time)} />
                <KV k="Last decision reason" v={scaling?.reason ?? "—"} />
                <KV k="Policy min/max" v={scaling?.min_replicas != null ? `${scaling.min_replicas} / ${scaling.max_replicas}` : "—"} />
                <KV k="Target CPU util" v={scaling?.target_cpu_utilization != null ? `${num(scaling.target_cpu_utilization * 100, 1)}%` : "—"} />
              </div>
            </div>

            {loading && (
              <div style={{ marginTop: 10, color: "rgba(229,231,235,0.7)" }}>
                Loading…
              </div>
            )}
          </Card>
        </div>
      </div>

      <div style={{ marginTop: 16, color: "rgba(229,231,235,0.55)", fontSize: 12, lineHeight: 1.5 }}>
        Tip: Use the load generator endpoints (provided in backend) to create spikes and watch the predictor recommend replicas before
        reactive HPA would typically catch up.
      </div>
    </div>
  );
}