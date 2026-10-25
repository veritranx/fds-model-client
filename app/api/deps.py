"""Dependency injection providers for database and model predictor."""

from app.models.predictor import ModelPredictor, predictor
from app.db.repository import LogPersistenceQueue, persistence_queue


def get_predictor() -> ModelPredictor:
    """Dependency provider returning the warmed model predictor."""
    return predictor


def get_persistence_queue() -> LogPersistenceQueue:
    """Dependency provider returning the async persistence queue."""
    return persistence_queue
