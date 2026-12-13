"""API routes for inference, batch processing, and health probes."""

import asyncio
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from app.models.schemas import (
    TransactionRequest,
    PredictionResponse,
    BatchPredictionResponse,
    HealthResponse,
    ReadinessResponse,
)
from app.models.predictor import ModelPredictor
from app.api.deps import get_predictor, get_persistence_queue
from app.db.repository import LogPersistenceQueue, ScoredLogRepository
from app.db.session import check_db_health
from app.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter()


@router.post(
    "/predict",
    response_model=PredictionResponse,
    status_code=status.HTTP_200_OK,
    summary="Single Transaction Fraud Inference",
    description="Scores a single transaction against the ML model and asynchronously persists audit logs to PostgreSQL.",
)
async def predict_transaction(
    payload: TransactionRequest,
    model: ModelPredictor = Depends(get_predictor),
    queue: LogPersistenceQueue = Depends(get_persistence_queue),
) -> PredictionResponse:
    """Execute model prediction via upstream HTTP call and non-blocking audit logging."""
    try:
        response, scored_record = await model.predict_single(payload)
    except Exception as e:
        logger.error("Error during single prediction", transaction_id=payload.transaction_id, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Inference execution failed: {str(e)}"
        )

    # Enqueue record asynchronously without blocking client HTTP response
    await queue.enqueue(scored_record)

    logger.info(
        "Inference completed",
        transaction_id=response.transaction_id,
        decision=response.decision,
        risk_level=response.risk_level,
        fraud_probability=response.fraud_probability,
        latency_ms=response.inference_latency_ms,
        model_version=response.model_version,
    )

    return response


@router.post(
    "/predict/batch",
    response_model=BatchPredictionResponse,
    status_code=status.HTTP_200_OK,
    summary="High-Throughput Batch Fraud Inference",
    description="Vectorized inference for up to 500 transactions with direct bulk persistence to PostgreSQL.",
)
async def predict_batch_transactions(
    payloads: List[TransactionRequest],
    model: ModelPredictor = Depends(get_predictor),
) -> BatchPredictionResponse:
    """Execute batch inference via upstream model service and bulk persist."""
    if not payloads:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Batch payload cannot be empty")

    if len(payloads) > 500:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Batch payload exceeds maximum allowed size of 500 records"
        )

    try:
        predictions, records, batch_latency = await model.predict_batch(payloads)
    except Exception as e:
        logger.error("Error during batch prediction", batch_size=len(payloads), error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch inference execution failed: {str(e)}"
        )

    # Bulk insert batch into PostgreSQL asynchronously
    asyncio.create_task(ScoredLogRepository.insert_batch(records))

    logger.info(
        "Batch inference completed",
        total_processed=len(predictions),
        batch_latency_ms=round(batch_latency, 2),
    )

    return BatchPredictionResponse(
        predictions=predictions,
        total_processed=len(predictions),
        batch_latency_ms=round(batch_latency, 2),
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Liveness Probe",
)
async def health_liveness() -> HealthResponse:
    """Kubernetes liveness probe verifying server responds."""
    return HealthResponse(
        status="UP",
        service=settings.APP_NAME,
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    status_code=status.HTTP_200_OK,
    summary="Readiness Probe",
)
async def health_readiness(
    model: ModelPredictor = Depends(get_predictor),
) -> ReadinessResponse:
    """Kubernetes readiness probe verifying model upstream is responding and DB responds."""
    model_ok = await model.check_health()
    db_ok = await check_db_health()

    is_ready = model_ok and db_ok

    if not is_ready:
        logger.warning("Readiness probe check failed", model_loaded=model_ok, database_connected=db_ok)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "NOT_READY",
                "model_loaded": model_ok,
                "database_connected": db_ok,
            }
        )

    return ReadinessResponse(
        status="READY",
        model_loaded=model_ok,
        database_connected=db_ok,
    )
