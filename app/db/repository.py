"""Repository layer for persisting scored inference logs into PostgreSQL with fail-safe fallback."""

import json
import asyncio
from typing import List, Dict, Any
from sqlalchemy import text
from app.db.session import engine
from app.config import settings
from app.utils.logger import get_logger
from app.utils.metrics import DB_LOG_BATCH_COUNTER

logger = get_logger(__name__)

INSERT_SCORED_LOG_SQL = text("""
    INSERT INTO scored_log (
        transaction_id, customer_id, merchant_id, device_id,
        amount, currency, old_balance, new_balance, balance_delta_check,
        credit_limit, credit_utilization, credit_score,
        transaction_hour, transaction_dow, is_weekend, is_holiday,
        month, quarter,
        mcc_code, mcc_category, merchant_sector, payment_rail, transaction_status,
        is_international, is_round_amount, device_type, device_os,
        trusted_device_count, new_device_flag,
        city, country, distance_from_home_km, account_type,
        customer_segment, account_age_days, transaction_velocity_1h,
        is_fraud, fraud_probability, certainty_pct,
        risk_level, decision, model_version, inference_latency_ms
    ) VALUES (
        :transaction_id, :customer_id, :merchant_id, :device_id,
        :amount, :currency, :old_balance, :new_balance, :balance_delta_check,
        :credit_limit, :credit_utilization, :credit_score,
        :transaction_hour, :transaction_dow, :is_weekend, :is_holiday,
        :month, :quarter,
        :mcc_code, :mcc_category, :merchant_sector, :payment_rail, :transaction_status,
        :is_international, :is_round_amount, :device_type, :device_os,
        :trusted_device_count, :new_device_flag,
        :city, :country, :distance_from_home_km, :account_type,
        :customer_segment, :account_age_days, :transaction_velocity_1h,
        :is_fraud, :fraud_probability, :certainty_pct,
        :risk_level, :decision, :model_version, :inference_latency_ms
    )
""")


class ScoredLogRepository:
    """Repository handling single and batch insertions into PostgreSQL with rotating file fallback."""

    @staticmethod
    def _fallback_log(records: List[Dict[str, Any]], error_msg: str):
        """Append records to rotating JSON file if database is unavailable."""
        try:
            with open(settings.FALLBACK_LOG_PATH, "a", encoding="utf-8") as f:
                for r in records:
                    f.write(json.dumps(r) + "\n")
            logger.warning(
                "Persisted inference logs to local fallback file due to DB failure",
                count=len(records),
                error=error_msg,
                path=settings.FALLBACK_LOG_PATH,
            )
            DB_LOG_BATCH_COUNTER.labels(status="fallback_file").inc(len(records))
        except Exception as file_err:
            logger.critical("Catastrophic logging failure: unable to write fallback file", error=str(file_err))

    @classmethod
    async def insert_batch(cls, records: List[Dict[str, Any]]) -> bool:
        """Insert a batch of scored transaction logs into PostgreSQL."""
        if not records:
            return True

        try:
            async with engine.begin() as conn:
                await conn.execute(INSERT_SCORED_LOG_SQL, records)
            DB_LOG_BATCH_COUNTER.labels(status="success").inc(len(records))
            return True
        except Exception as e:
            logger.error("Failed to insert scored logs into PostgreSQL", error=str(e), count=len(records))
            cls._fallback_log(records, str(e))
            DB_LOG_BATCH_COUNTER.labels(status="error").inc(len(records))
            return False

    @classmethod
    async def insert_single(cls, record: Dict[str, Any]) -> bool:
        """Direct insertion for single record."""
        return await cls.insert_batch([record])


class LogPersistenceQueue:
    """Non-blocking asynchronous bounded queue and batch flusher."""

    def __init__(self, maxsize: int = settings.DB_QUEUE_MAX_SIZE):
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self.flusher_task: asyncio.Task = None
        self._running = False

    async def enqueue(self, record: Dict[str, Any]) -> None:
        """Enqueue record non-blockingly; if queue full, log warning & write directly to fallback."""
        try:
            self.queue.put_nowait(record)
        except asyncio.QueueFull:
            logger.error("Async DB persistence queue full; routing directly to fallback file")
            ScoredLogRepository._fallback_log([record], "Async Queue Full")

    async def start(self) -> None:
        """Start background queue processor loop."""
        self._running = True
        self.flusher_task = asyncio.create_task(self._flush_loop())
        logger.info("Async DB persistence queue worker started")

    async def stop(self) -> None:
        """Gracefully drain and flush queue before shutdown."""
        self._running = False
        if self.flusher_task:
            self.flusher_task.cancel()
            try:
                await self.flusher_task
            except asyncio.CancelledError:
                pass

        # Drain remaining items
        remaining: List[Dict[str, Any]] = []
        while not self.queue.empty():
            try:
                remaining.append(self.queue.get_nowait())
            except asyncio.QueueEmpty:
                break

        if remaining:
            logger.info("Flushing remaining records during shutdown", count=len(remaining))
            await ScoredLogRepository.insert_batch(remaining)

    async def _flush_loop(self) -> None:
        """Periodic batch flusher loop."""
        batch: List[Dict[str, Any]] = []
        last_flush = asyncio.get_event_loop().time()

        while self._running:
            try:
                timeout = max(0.01, settings.DB_BATCH_FLUSH_INTERVAL_SECONDS - (asyncio.get_event_loop().time() - last_flush))
                try:
                    record = await asyncio.wait_for(self.queue.get(), timeout=timeout)
                    batch.append(record)
                    self.queue.task_done()
                except asyncio.TimeoutError:
                    pass

                now = asyncio.get_event_loop().time()
                time_to_flush = (now - last_flush) >= settings.DB_BATCH_FLUSH_INTERVAL_SECONDS
                size_to_flush = len(batch) >= settings.DB_BATCH_SIZE

                if batch and (time_to_flush or size_to_flush):
                    records_to_insert = batch[:]
                    batch.clear()
                    last_flush = now
                    await ScoredLogRepository.insert_batch(records_to_insert)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Error in async persistence queue worker", error=str(e))
                await asyncio.sleep(0.5)


# Global persistence queue singleton
persistence_queue = LogPersistenceQueue()
