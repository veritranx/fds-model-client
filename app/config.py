"""Application configuration module using Pydantic Settings."""

from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Production application settings loaded from environment variables."""

    # Server Settings
    APP_NAME: str = "fds-model-client"
    APP_ENV: str = "production"
    DEBUG: bool = False
    HOST: str = "0.0.0.0"
    PORT: int = 8080
    WORKERS: int = 4
    LOG_LEVEL: str = "INFO"

    # Upstream Model HTTP Service Settings
    MODEL_ENDPOINT_URL: str = "http://localhost:8000"
    MODEL_REQUEST_TIMEOUT_SECONDS: float = 5.0


    # Database Settings
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/fds_db"
    DB_POOL_MIN_SIZE: int = 5
    DB_POOL_MAX_SIZE: int = 20
    DB_POOL_MAX_OVERFLOW: int = 10
    DB_POOL_RECYCLE_SECONDS: int = 1800
    DB_POOL_PRE_PING: bool = True

    # Async Database Queue / Background Persistence Settings
    DB_QUEUE_MAX_SIZE: int = 10000
    DB_BATCH_SIZE: int = 100
    DB_BATCH_FLUSH_INTERVAL_SECONDS: float = 0.5
    FALLBACK_LOG_PATH: str = "logs/scored_fallback.log"

    # Model Settings
    MODEL_PATH: Optional[str] = None
    MODEL_VERSION: str = "v1.1.0"
    THRESHOLD_APPROVE: float = 0.30
    THRESHOLD_DECLINE: float = 0.70

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )


settings = Settings()
