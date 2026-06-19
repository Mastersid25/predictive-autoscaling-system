from fastapi import FastAPI
import time
import random
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response

app = FastAPI()

# Prometheus metrics
REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["endpoint"]
)

REQUEST_LATENCY = Histogram(
    "http_request_latency_seconds",
    "Request latency",
    ["endpoint"]
)

def simulate_delay(min_s, max_s):
    time.sleep(random.uniform(min_s, max_s))


# --------------------
# Health endpoint (CRITICAL)
# --------------------
@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/home")
def home():
    REQUEST_COUNT.labels("/home").inc()
    with REQUEST_LATENCY.labels("/home").time():
        simulate_delay(0.1, 0.3)
    return {"page": "Home"}


@app.get("/video")
def video():
    REQUEST_COUNT.labels("/video").inc()
    with REQUEST_LATENCY.labels("/video").time():
        simulate_delay(0.5, 1.5)
    return {"page": "Video Streaming"}


@app.get("/quiz")
def quiz():
    REQUEST_COUNT.labels("/quiz").inc()
    with REQUEST_LATENCY.labels("/quiz").time():
        simulate_delay(0.3, 0.8)
    return {"page": "Quiz Page"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# --------------------
# Start server (IMPORTANT)
# --------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
