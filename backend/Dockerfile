FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend code INCLUDING model.joblib
COPY . .

EXPOSE 8000

ENV MODEL_PATH=/app/model.joblib \
    ROLE=control \
    PROMETHEUS_URL=http://prometheus:9090 \
    TARGET_NAMESPACE=default \
    TARGET_DEPLOYMENT=autoscaling-app

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
