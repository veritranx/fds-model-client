# Production-Grade FastAPI & PostgreSQL Model Serving Service

A high-throughput, enterprise-ready Python web application acting as an intelligent inference gateway between client applications and a Machine Learning model. Built on **FastAPI (ASGI / Uvicorn)** and **PostgreSQL**.

---

## 1. Key Features

- **Pydantic v2 Ingestion**: Strict validation and type coercion across all 33 transaction attributes (identifiers, amounts, balances, time features, merchant/channel data, device signals, account context).
- **External Model HTTP Gateway Integration**:
  - Acts as a dedicated proxy/gateway forwarding inference payloads to an upstream Model HTTP Service (`POST /predict`).
  - Employs an asynchronous persistent connection pool via `httpx.AsyncClient` with configurable keep-alive limits and timeouts.
  - Startup HTTP warmup probe to eliminate cold-start latencies.
  - Fail-safe heuristic fallback engine if the upstream model service is unreachable.
- **Resilient Non-Blocking Persistence**:
  - Scored transaction features and model predictions are queued via an internal bounded `asyncio.Queue` and batch-inserted into PostgreSQL.
  - Fail-safe fallback: Automatically routes records to local rotating append-only JSON files (`logs/scored_fallback.log`) if PostgreSQL experiences transient outages.
- **Prometheus Telemetry**: Integrated metrics endpoint (`/metrics`) exposing request counts, latencies (P50, P95, P99), fraud decision ratios, and database persistence statuses.
- **Enterprise Observability**: Structured JSON logging powered by `structlog`.
- **Health & Readiness Probes**: Kubernetes-ready `/health` and `/health/ready` endpoints (checking both database connection and upstream model service reachability).
- **Multi-Stage Non-Root Docker Image**: Hardened container following defense-in-depth principles.

---

## 2. Project Layout

```text
fds-model-client/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI app creation & lifespan setup
│   ├── config.py            # Pydantic BaseSettings
│   ├── db/
│   │   ├── __init__.py
│   │   ├── session.py       # Async engine & pool management
│   │   └── repository.py    # Log persistence (single, batch & background queue)
│   ├── models/
│   │   ├── __init__.py
│   │   ├── schemas.py       # Pydantic request/response schemas (all 33 fields)
│   │   └── predictor.py     # External HTTP model client & fallback scoring
│   ├── api/
│   │   ├── __init__.py
│   │   ├── deps.py          # Dependency injection (db, predictor)
│   │   └── routes.py        # /predict, /predict/batch, /health, /health/ready
│   └── utils/
│       ├── __init__.py
│       ├── logger.py        # Structured JSON logger
│       └── metrics.py       # Prometheus instrumentation
├── sql/
│   └── schema.sql           # Database schema & indexes for scored_log table
├── tests/
│   ├── __init__.py
│   └── test_api.py          # Unit & integration test suite
├── Dockerfile               # Multi-stage non-root container
├── docker-compose.yml       # Orchestrated API & PostgreSQL services
├── requirements.txt         # Dependencies
└── README.md
```

---

## 3. Quickstart & Local Development

### Prerequisites
- Python 3.10+
- PostgreSQL 14+ (or Docker)
- Upstream Model Service running (e.g. on `http://localhost:8000`)

### Installation
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Environment Configuration
Create a `.env` file or export environment variables:
```env
APP_NAME=fds-model-client
APP_ENV=development
DEBUG=True
HOST=0.0.0.0
PORT=8080

# Upstream Model Endpoint
MODEL_ENDPOINT_URL=http://localhost:8000
MODEL_REQUEST_TIMEOUT_SECONDS=5.0

# Database Settings
DATABASE_URL=postgresql+asyncpg://postgres:postgrespassword@localhost:5432/fds_db
DB_POOL_MIN_SIZE=5
DB_POOL_MAX_SIZE=20

# Decision Thresholds
THRESHOLD_APPROVE=0.30
THRESHOLD_DECLINE=0.70
```

### Understanding Decision Thresholds & Risk Policy

The gateway translates the model's continuous fraud probability ($0.0 \le p \le 1.0$) into actionable business decisions using a **three-tier dual-threshold policy**:

```text
 Fraud Probability (0.0 to 1.0)
 
 [ 0.00 ] -------------------- [ 0.30 ] -------------------- [ 0.70 ] -------------------- [ 1.00 ]
           LOW RISK                      MEDIUM RISK                     HIGH RISK
           Decision: APPROVE             Decision: REVIEW                Decision: DECLINE
           is_fraud = False              is_fraud = False                is_fraud = True
```

1. **`THRESHOLD_APPROVE = 0.30` (Low Risk Tier)**:
   - **Condition**: `fraud_probability < 0.30`
   - **Outputs**: `decision: APPROVE`, `risk_level: LOW`, `is_fraud: false`
   - **Action**: Clean transaction indicators (familiar device, normal velocity, domestic, low amount). Automatically cleared with zero customer friction.

2. **The Middle Band `[0.30 to 0.70]` (Medium Risk / Grey Zone)**:
   - **Condition**: `0.30 <= fraud_probability < 0.70`
   - **Outputs**: `decision: REVIEW`, `risk_level: MEDIUM`, `is_fraud: false`
   - **Action**: Suspicious signals are present, but confidence is insufficient for an outright decline. Used by payment systems to trigger step-up challenges (e.g. 3-D Secure, SMS/Email OTP, biometric verification) or route to manual review queues, protecting checkout conversion rates from false positives.

3. **`THRESHOLD_DECLINE = 0.70` (High Risk Tier)**:
   - **Condition**: `fraud_probability >= 0.70`
   - **Outputs**: `decision: DECLINE`, `risk_level: HIGH`, `is_fraud: true`
   - **Action**: High-risk indicators (untrusted device, abnormal velocity, cross-border anomalies). Immediately declined to mitigate financial loss and chargeback liability.

> **Operational Tip**: Risk teams can dynamically tune these thresholds via `.env` without modifying model weights or redeploying code (e.g. lowering `THRESHOLD_DECLINE=0.60` during peak fraud holiday spikes).

### Running Locally
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```
- Interactive Swagger docs: `http://localhost:8080/docs`
- Prometheus metrics: `http://localhost:8080/metrics`
- Health check: `http://localhost:8080/health`
- Readiness probe: `http://localhost:8080/health/ready`

---

## 4. Running with Docker Compose

To boot both the PostgreSQL database and FastAPI gateway service:

```bash
docker-compose up -d --build
```

View real-time logs:
```bash
docker-compose logs -f api
```

Tear down:
```bash
docker-compose down -v
```

---

## 5. API Usage

### Single Prediction (`POST /predict`)
```bash
curl -X 'POST' \
  'http://0.0.0.0:8080/predict' \
  -H 'accept: */*' \
  -H 'Content-Type: application/json' \
  -d '{
  "account_age_days": 45,
  "account_type": "SAVINGS",
  "amount": 4500,
  "balance_delta_check": -4500,
  "city": "Lagos",
  "country": "NG",
  "credit_limit": 5000,
  "credit_score": 520,
  "credit_utilization": 0.9,
  "currency": "USD",
  "customer_id": "cust-42",
  "customer_segment": "RETAIL",
  "device_os": "Android",
  "device_type": "Mobile",
  "distance_from_home_km": 9200,
  "is_holiday": 0,
  "is_international": 1,
  "is_round_amount": 1,
  "is_weekend": 1,
  "mcc_category": "Electronics",
  "merchant_sector": "Retail",
  "month": 6,
  "new_balance": -4200,
  "new_device_flag": 1,
  "old_balance": 300,
  "payment_rail": "CRYPTO_GATEWAY",
  "quarter": 2,
  "transaction_dow": 6,
  "transaction_hour": 2,
  "transaction_id": "txn-demo-001",
  "transaction_status": "COMPLETED",
  "transaction_velocity_1h": 5,
  "trusted_device_count": 0
}'
```

**Response:**
```json
{
  "transaction_id": "txn-demo-001",
  "is_fraud": false,
  "fraud_probability": 0.0226,
  "certainty_pct": 97.74,
  "risk_level": "LOW",
  "decision": "APPROVE",
  "model_version": "v1",
  "inference_latency_ms": 4.12,
  "timestamp": "2026-10-25T20:25:00.000Z"
}
```

### High-Throughput Batch Prediction (`POST /predict/batch`)
Accepts an array of transactions (up to 500 items) and concurrently queries the model service across the HTTP connection pool, bulk-persisting to PostgreSQL:
```bash
curl -X 'POST' \
  'http://0.0.0.0:8080/predict/batch' \
  -H 'Content-Type: application/json' \
  -d '[
    {
      "transaction_id": "txn-001",
      "amount": 25.0,
      "transaction_hour": 10,
      "transaction_dow": 1,
      "month": 3,
      "quarter": 1
    },
    {
      "transaction_id": "txn-002",
      "amount": 9500.0,
      "transaction_hour": 3,
      "transaction_dow": 5,
      "month": 3,
      "quarter": 1,
      "new_device_flag": 1,
      "is_international": 1
    }
  ]'
```

---

## 6. Running Tests

```bash
uv run --with-requirements requirements.txt pytest tests/ -v
# or
pytest tests/ -v
```