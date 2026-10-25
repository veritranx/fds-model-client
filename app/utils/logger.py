"""Structured logging configuration using structlog."""

import logging
import sys
import os
import structlog
from app.config import settings


def setup_logging():
    """Configure structured JSON logging for the application."""
    # Ensure logs directory exists for fallback logging
    fallback_dir = os.path.dirname(settings.FALLBACK_LOG_PATH)
    if fallback_dir:
        os.makedirs(fallback_dir, exist_ok=True)

    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = __name__):
    """Retrieve structured logger instance."""
    return structlog.get_logger(name)
