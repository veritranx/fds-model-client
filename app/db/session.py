"""Database session and async connection pool management."""

from typing import AsyncGenerator
import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import text
from sqlalchemy.engine import make_url, URL
from app.config import settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

_DEFAULT_FALLBACK_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/fds_db"


def _normalize_database_url(raw_url: str) -> str | URL:
    """Normalize PostgreSQL URLs (including DO Managed DB / empty or malformed secret) for asyncpg."""
    url = (raw_url or "").strip().strip('"').strip("'")
    if url.startswith("DATABASE_URL="):
        url = url[len("DATABASE_URL="):].strip().strip('"').strip("'")

    if url:
        if url.startswith("postgres://"):
            url = "postgresql+asyncpg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://"):]
        if "sslmode=" in url:
            url = url.replace("sslmode=", "ssl=")
        try:
            make_url(url)
            return url
        except Exception as e:
            logger.error(
                "Invalid DATABASE_URL format; falling back",
                error=str(e),
                prefix=url.split("://")[0] if "://" in url else "no-scheme",
            )

    # Optional component fallback (matches fds-ai-model env vars)
    db_host = os.environ.get("FDS_DB_HOST", "").strip()
    if db_host:
        return URL.create(
            drivername="postgresql+asyncpg",
            username=os.environ.get("FDS_DB_USER", "doadmin").strip(),
            password=os.environ.get("FDS_DB_PASSWORD", ""),
            host=db_host,
            port=int(os.environ.get("FDS_DB_PORT", "25060")),
            database=os.environ.get("FDS_DB_NAME", "defaultdb").strip(),
            query={"ssl": os.environ.get("FDS_DB_SSLMODE", "require").strip()},
        )

    logger.error("DATABASE_URL is missing or invalid; using local placeholder URL (set DATABASE_URL secret in DigitalOcean)")
    return _DEFAULT_FALLBACK_URL


# Initialize Async Engine with production connection pool configuration
engine = create_async_engine(
    _normalize_database_url(settings.DATABASE_URL),
    pool_size=settings.DB_POOL_MIN_SIZE,
    max_overflow=settings.DB_POOL_MAX_OVERFLOW,
    pool_recycle=settings.DB_POOL_RECYCLE_SECONDS,
    pool_pre_ping=settings.DB_POOL_PRE_PING,
    echo=settings.DEBUG,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency provider yielding transactional async database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_db_health() -> bool:
    """Check connectivity to PostgreSQL database (readiness probe)."""
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            return result.scalar() == 1
    except Exception as e:
        logger.warning("Database health check failed", error=str(e))
        return False


async def init_db_schema() -> None:
    """Ensure database schema is created on startup if missing."""
    schema_sql = """
    CREATE TABLE IF NOT EXISTS scored_log (
        id                      BIGSERIAL       PRIMARY KEY,
        transaction_id          TEXT            NOT NULL,
        customer_id             TEXT,
        merchant_id             TEXT,
        device_id               TEXT,
        amount                  DOUBLE PRECISION,
        currency                TEXT            DEFAULT 'USD',
        old_balance             DOUBLE PRECISION,
        new_balance             DOUBLE PRECISION,
        balance_delta_check     DOUBLE PRECISION,
        credit_limit            DOUBLE PRECISION,
        credit_utilization      DOUBLE PRECISION,
        credit_score            DOUBLE PRECISION,
        transaction_hour        INTEGER,
        transaction_dow         INTEGER,
        is_weekend              INTEGER,
        is_holiday              INTEGER,
        month                   INTEGER,
        quarter                 INTEGER,
        mcc_code                TEXT,
        mcc_category            TEXT,
        merchant_sector         TEXT,
        payment_rail            TEXT,
        transaction_status      TEXT,
        is_international        INTEGER,
        is_round_amount         INTEGER,
        device_type             TEXT,
        device_os               TEXT,
        trusted_device_count    INTEGER,
        new_device_flag         INTEGER,
        city                    TEXT,
        country                 TEXT,
        distance_from_home_km   DOUBLE PRECISION,
        account_type            TEXT,
        customer_segment        TEXT,
        account_age_days        DOUBLE PRECISION,
        transaction_velocity_1h DOUBLE PRECISION,
        is_fraud                BOOLEAN         NOT NULL,
        fraud_probability       DOUBLE PRECISION NOT NULL,
        certainty_pct           DOUBLE PRECISION,
        risk_level              TEXT,
        decision                TEXT,
        model_version           TEXT,
        inference_latency_ms    DOUBLE PRECISION,
        scored_at               TIMESTAMPTZ     NOT NULL DEFAULT NOW()
    );
    ALTER TABLE scored_log ADD COLUMN IF NOT EXISTS decision TEXT;
    ALTER TABLE scored_log ADD COLUMN IF NOT EXISTS inference_latency_ms DOUBLE PRECISION;
    CREATE INDEX IF NOT EXISTS idx_scored_log_transaction_id ON scored_log (transaction_id);
    CREATE INDEX IF NOT EXISTS idx_scored_log_scored_at ON scored_log (scored_at DESC);
    CREATE INDEX IF NOT EXISTS idx_scored_log_risk_level ON scored_log (risk_level);
    """
    try:
        async with engine.begin() as conn:
            await conn.execute(text(schema_sql))
        logger.info("Database schema initialized successfully")
    except Exception as e:
        logger.error("Could not auto-initialize DB schema (Postgres might be offline or initializing)", error=str(e))
