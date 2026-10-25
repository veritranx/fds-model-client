"""Prometheus metrics instrumentation."""

from prometheus_fastapi_instrumentator import Instrumentator
from prometheus_client import Counter, Histogram

# Custom Domain Metrics
PREDICTION_COUNTER = Counter(
    "fraud_predictions_total",
    "Total fraud predictions evaluated",
    ["decision", "risk_level", "model_version"],
)

INFERENCE_LATENCY_HISTOGRAM = Histogram(
    "model_inference_latency_seconds",
    "Model inference latency distribution in seconds",
    ["model_version"],
    buckets=[0.001, 0.002, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0],
)

DB_LOG_BATCH_COUNTER = Counter(
    "db_scored_log_inserted_total",
    "Total transaction prediction records persisted to PostgreSQL",
    ["status"],
)


def setup_metrics(app):
    """Setup and expose Prometheus metrics endpoint on the FastAPI application."""
    instrumentator = Instrumentator(
        should_group_status_codes=True,
        should_ignore_untemplated=True,
        should_respect_env_var=True,
        env_var_name="ENABLE_METRICS",
        excluded_handlers=["/metrics", "/health", "/health/ready"],
    )
    instrumentator.instrument(app).expose(app, endpoint="/metrics")
