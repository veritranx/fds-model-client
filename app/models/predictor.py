"""Model client communicating with external ML model HTTP service with fail-safe fallback."""

import time
import asyncio
from typing import List, Dict, Any, Tuple, Optional
import httpx
from app.config import settings
from app.models.schemas import TransactionRequest, PredictionResponse
from app.utils.logger import get_logger
from app.utils.metrics import PREDICTION_COUNTER, INFERENCE_LATENCY_HISTOGRAM

logger = get_logger(__name__)


class ModelPredictor:
    """Gateway client that invokes the external Model HTTP service."""

    def __init__(self, endpoint_url: str = None, version: str = None):
        self.endpoint_url = (endpoint_url or settings.MODEL_ENDPOINT_URL).rstrip("/")
        self.version = version or settings.MODEL_VERSION
        self.client: Optional[httpx.AsyncClient] = None
        self.is_loaded = False

    async def start(self) -> None:
        """Initialize persistent HTTP connection pool for model inference."""
        self.client = httpx.AsyncClient(
            base_url=self.endpoint_url,
            timeout=httpx.Timeout(settings.MODEL_REQUEST_TIMEOUT_SECONDS, connect=2.0),
            limits=httpx.Limits(max_keepalive_connections=50, max_connections=200),
        )
        self.is_loaded = True
        logger.info("Initialized external model HTTP client", endpoint=self.endpoint_url)

    async def close(self) -> None:
        """Close HTTP client connection pool."""
        if self.client:
            await self.client.aclose()
            self.client = None
            self.is_loaded = False
            logger.info("Closed external model HTTP client")

    async def check_health(self) -> bool:
        """Verify upstream model service is responding."""
        if not self.client:
            return False
        try:
            resp = await self.client.get("/health")
            return resp.status_code == 200
        except Exception as e:
            logger.warning("Upstream model service health check failed", endpoint=self.endpoint_url, error=str(e))
            return False

    async def warmup(self) -> None:
        """Warm up upstream model endpoint with dummy request to prime connections and cache."""
        dummy_request = TransactionRequest(
            transaction_id="warmup-001",
            amount=100.0,
            transaction_hour=12,
            transaction_dow=2,
            month=5,
            quarter=2,
        )
        try:
            await self.predict_single(dummy_request)
            logger.info("Model warmup over HTTP completed successfully", endpoint=self.endpoint_url)
        except Exception as e:
            logger.warning("Model warmup over HTTP encountered warning (will still proceed)", error=str(e))

    def _determine_verdict(self, prob: float) -> Tuple[bool, str, str, float]:
        """Derive risk level, decision, and certainty percentage from probability."""
        approve_threshold = settings.THRESHOLD_APPROVE
        decline_threshold = settings.THRESHOLD_DECLINE

        if prob >= decline_threshold:
            risk_level = "HIGH"
            decision = "DECLINE"
            is_fraud = True
            certainty_pct = round(prob * 100, 2)
        elif prob >= approve_threshold:
            risk_level = "MEDIUM"
            decision = "REVIEW"
            is_fraud = False
            certainty_pct = round((1.0 - abs(0.5 - prob) * 2) * 100, 2)
        else:
            risk_level = "LOW"
            decision = "APPROVE"
            is_fraud = False
            certainty_pct = round((1.0 - prob) * 100, 2)

        return is_fraud, risk_level, decision, certainty_pct

    def _fallback_heuristic(self, req: TransactionRequest) -> float:
        """Heuristic risk probability estimator if upstream HTTP service is unreachable."""
        risk_score = 0.05
        if req.is_international == 1:
            risk_score += 0.20
        if req.new_device_flag == 1:
            risk_score += 0.15
        if req.transaction_velocity_1h >= 5:
            risk_score += 0.25
        elif req.transaction_velocity_1h >= 3:
            risk_score += 0.10
        if req.distance_from_home_km > 5000:
            risk_score += 0.20
        if req.amount > 3000:
            risk_score += 0.15
        if req.payment_rail == "CRYPTO_GATEWAY":
            risk_score += 0.15

        return float(min(max(risk_score, 0.001), 0.999))

    async def predict_single(self, req: TransactionRequest) -> Tuple[PredictionResponse, Dict[str, Any]]:
        """Call external Model HTTP endpoint `/predict` asynchronously."""
        start_time = time.perf_counter()
        req_payload = req.model_dump()

        prob: float
        is_fraud: bool
        risk_level: str
        decision: str
        certainty_pct: float
        model_version: str = self.version

        try:
            if not self.client:
                self.client = httpx.AsyncClient(
                    base_url=self.endpoint_url,
                    timeout=httpx.Timeout(settings.MODEL_REQUEST_TIMEOUT_SECONDS, connect=2.0),
                    limits=httpx.Limits(max_keepalive_connections=50, max_connections=200),
                )
                self.is_loaded = True

            resp = await self.client.post("/predict", json=req_payload)
            resp.raise_for_status()
            data = resp.json()

            # Upstream model returns:
            # {"transaction_id": ..., "is_fraud": bool, "fraud_probability": float, "certainty_pct": float, "risk_level": ..., "model_version": ...}
            prob = float(data.get("fraud_probability", 0.0))
            model_version = data.get("model_version", self.version)

            # Derive standard decision & risk according to gateway thresholds
            is_fraud, risk_level, decision, certainty_pct = self._determine_verdict(prob)

        except Exception as e:
            logger.error(
                "Upstream model HTTP call failed, falling back to local heuristic estimator",
                endpoint=f"{self.endpoint_url}/predict",
                transaction_id=req.transaction_id,
                error=str(e),
            )
            prob = self._fallback_heuristic(req)
            is_fraud, risk_level, decision, certainty_pct = self._determine_verdict(prob)
            model_version = f"{self.version}-fallback"

        latency_ms = (time.perf_counter() - start_time) * 1000.0

        # Prometheus metrics
        PREDICTION_COUNTER.labels(decision=decision, risk_level=risk_level, model_version=model_version).inc()
        INFERENCE_LATENCY_HISTOGRAM.labels(model_version=model_version).observe(latency_ms / 1000.0)

        response = PredictionResponse(
            transaction_id=req.transaction_id,
            is_fraud=is_fraud,
            fraud_probability=round(prob, 4),
            certainty_pct=certainty_pct,
            risk_level=risk_level,
            decision=decision,
            model_version=model_version,
            inference_latency_ms=round(latency_ms, 3),
        )

        scored_record = {
            **req_payload,
            "is_fraud": is_fraud,
            "fraud_probability": round(prob, 4),
            "certainty_pct": certainty_pct,
            "risk_level": risk_level,
            "decision": decision,
            "model_version": model_version,
            "inference_latency_ms": round(latency_ms, 3),
        }

        return response, scored_record

    async def predict_batch(self, requests: List[TransactionRequest]) -> Tuple[List[PredictionResponse], List[Dict[str, Any]], float]:
        """Perform concurrent batched inference calls to the upstream model endpoint."""
        start_time = time.perf_counter()

        # Execute single prediction calls concurrently across the connection pool
        tasks = [self.predict_single(req) for req in requests]
        results = await asyncio.gather(*tasks)

        predictions = [res[0] for res in results]
        records = [res[1] for res in results]

        total_latency_ms = (time.perf_counter() - start_time) * 1000.0
        return predictions, records, total_latency_ms


# Global singleton instance
predictor = ModelPredictor()
