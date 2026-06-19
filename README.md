# Predictive Auto-Scaling System for Cloud Applications using Machine Learning

## Overview

Predictive Auto-Scaling System is a Machine Learning powered cloud-native solution that proactively scales Kubernetes applications before traffic spikes occur.

Unlike traditional reactive scaling approaches that rely on threshold-based metrics, this system predicts future demand using historical workload data and automatically adjusts the number of application replicas.

The system combines Prometheus monitoring, FastAPI services, Kubernetes orchestration, and an XGBoost prediction model to provide intelligent resource management.

---

## Features

- Real-time workload monitoring
- Prometheus metrics integration
- Machine Learning based demand prediction
- Kubernetes deployment scaling
- FastAPI backend services
- React dashboard for visualization
- Dockerized microservices
- Minikube deployment support
- Proactive scaling decisions

---

## System Architecture

Traffic Generator
↓
Autoscaling Application
↓
Prometheus Metrics Collection
↓
FastAPI Backend Controller
↓
XGBoost Prediction Model
↓
Scaling Engine
↓
Kubernetes API
↓
Deployment Replica Adjustment

---

## Technology Stack

### Backend

- FastAPI
- Python
- Kubernetes Python Client
- Prometheus API

### Frontend

- React
- Vite

### Machine Learning

- XGBoost
- Pandas
- NumPy
- Joblib

### DevOps

- Docker
- Docker Compose
- Kubernetes
- Minikube
- Prometheus

---

## Project Structure

```text
project-root/
│
├── backend/
│   ├── main.py
│   ├── predictor.py
│   ├── prom_client.py
│   ├── scaling_engine.py
│
├── frontend/
│
├── dummy-app/
│
├── prometheus/
│
├── kubernetes/
│
├── ml/
│
├── docker-compose.yml
│
└── README.md
```

---

## Workflow

### 1. Metrics Collection

Prometheus continuously collects:

- Requests Per Second (RPS)
- CPU Usage
- Memory Usage

### 2. Demand Prediction

The ML model predicts future workload based on historical metrics.

### 3. Scaling Decision

The backend calculates the optimal number of replicas required to handle the predicted traffic.

### 4. Kubernetes Scaling

The scaling engine updates the Deployment replica count through the Kubernetes API.

---

## Installation

### Prerequisites

- Docker
- Docker Compose
- Kubernetes
- Minikube
- kubectl
- Prometheus
- Python 3.11+

---

## Running with Docker

```bash
docker compose up --build
```

Services:

- Frontend: http://localhost:3000
- Backend: http://localhost:8000
- FastAPI Docs: http://localhost:8000/docs
- Prometheus: http://localhost:9090
```

---

## Deploying on Kubernetes

Start Minikube:

```bash
minikube start
```

Enable Metrics Server:

```bash
minikube addons enable metrics-server
```

Apply Kubernetes Resources:

```bash
kubectl apply -f kubernetes/
```

Verify Pods:

```bash
kubectl get pods
```

Verify Services:

```bash
kubectl get svc
```

---

## Machine Learning Model

The system uses XGBoost for demand forecasting.

Input Features:

- Requests Per Second
- CPU Usage
- Memory Usage

Output:

- Predicted future workload
- Recommended replica count

---

## Future Improvements

- LSTM-based workload forecasting
- Multi-cluster support
- Reinforcement Learning based scaling
- Grafana dashboard integration
- Cost-aware scaling policies

---

## Results

The project demonstrates how Machine Learning can be integrated with Kubernetes to achieve proactive resource management and reduce application latency during traffic spikes.

---


