import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.models.schemas import TransactionRequest

SAMPLE_PAYLOAD = {
    "transaction_id": "txn-test-001",
    "customer_id": "cust-42",
    "amount": 4500.0,
    "currency": "USD",
    "old_balance": 300.0,
    "new_balance": -4200.0,
    "balance_delta_check": -4500.0,
    "credit_limit": 5000.0,
    "credit_score": 520.0,
    "credit_utilization": 0.9,
    "transaction_hour": 2,
    "transaction_dow": 6,
    "is_weekend": 1,
    "is_holiday": 0,
    "month": 6,
    "quarter": 2,
    "mcc_category": "Electronics",
    "merchant_sector": "Retail",
    "payment_rail": "CRYPTO_GATEWAY",
    "transaction_status": "COMPLETED",
    "is_international": 1,
    "is_round_amount": 1,
    "device_type": "Mobile",
    "device_os": "Android",
    "trusted_device_count": 0,
    "new_device_flag": 1,
    "city": "Lagos",
    "country": "NG",
    "distance_from_home_km": 9200.0,
    "account_type": "SAVINGS",
    "customer_segment": "RETAIL",
    "account_age_days": 45.0,
    "transaction_velocity_1h": 5.0
}


@pytest.mark.asyncio
async def test_health_liveness():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "UP"


@pytest.mark.asyncio
async def test_predict_single():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/predict", json=SAMPLE_PAYLOAD)
        assert response.status_code == 200
        data = response.json()
        assert data["transaction_id"] == "txn-test-001"
        assert "is_fraud" in data
        assert "fraud_probability" in data
        assert "certainty_pct" in data
        assert "risk_level" in data
        assert "decision" in data
        assert "inference_latency_ms" in data
        assert isinstance(data["model_version"], str) and len(data["model_version"]) > 0


@pytest.mark.asyncio
async def test_predict_batch():
    batch_payload = [SAMPLE_PAYLOAD, {**SAMPLE_PAYLOAD, "transaction_id": "txn-test-002", "amount": 50.0}]
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/predict/batch", json=batch_payload)
        assert response.status_code == 200
        data = response.json()
        assert data["total_processed"] == 2
        assert len(data["predictions"]) == 2
        assert data["predictions"][0]["transaction_id"] == "txn-test-001"
        assert data["predictions"][1]["transaction_id"] == "txn-test-002"
