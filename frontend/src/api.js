import axios from "axios";

function getApiBase() {
  const w = window;
  const fromWindow = w && w.__API_BASE__;
  if (fromWindow && typeof fromWindow === "string" && fromWindow.length > 0) {
    return fromWindow.replace(/\/$/, "");
  }
  return "http://localhost:8000";
}

export const API_BASE = getApiBase();

export const http = axios.create({
  baseURL: API_BASE,
  timeout: 10000
});

export async function fetchHealth() {
  const res = await http.get("/api/health");
  return res.data;
}

export async function fetchCurrentMetrics() {
  const res = await http.get("/api/metrics/current");
  return res.data;
}

export async function fetchPrediction() {
  const res = await http.get("/api/predictions/next");
  return res.data;
}

export async function fetchScalingStatus() {
  const res = await http.get("/api/scaling/status");
  return res.data;
}

export async function requestScaleNow() {
  const res = await http.post("/api/scaling/actuate");
  return res.data;
}