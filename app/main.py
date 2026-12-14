"""FastAPI main application module with lifespan management and Prometheus metrics."""

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.utils.logger import setup_logging, get_logger
from app.utils.metrics import setup_metrics
from app.models.predictor import predictor
from app.db.session import init_db_schema, engine
from app.db.repository import persistence_queue
from app.api.routes import router as api_router

# Initialize structured logging before anything else
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan: DB initialization, model HTTP client, background workers, and graceful shutdown."""
    logger.info("Starting up FastAPI Inference Gateway", app_name=settings.APP_NAME, version=settings.MODEL_VERSION)

    # 1. Initialize DB Schema if possible (bounded so startup never blocks health checks)
    try:
        await asyncio.wait_for(init_db_schema(), timeout=5.0)
    except asyncio.TimeoutError:
        logger.warning("Database schema initialization timed out during startup; continuing")

    # 2. Start Model HTTP Client and warm-up (non-blocking if upstream is slow)
    await predictor.start()
    try:
        await asyncio.wait_for(predictor.warmup(), timeout=3.0)
    except asyncio.TimeoutError:
        logger.warning("Model warmup timed out during startup; continuing")

    # 3. Start Background Database Persistence Queue
    await persistence_queue.start()

    yield

    # Shutdown sequence
    logger.info("Initiating graceful shutdown...")

    # Stop and drain DB queue
    await persistence_queue.stop()

    # Close Model HTTP Client
    await predictor.close()

    # Dispose database connection pool
    await engine.dispose()

    logger.info("Shutdown complete.")


def create_app() -> FastAPI:
    """Factory function to build and configure the FastAPI application."""
    app = FastAPI(
        title="FDS ML Inference Gateway",
        description="Production-grade, enterprise-ready inference gateway with async PostgreSQL prediction logging.",
        version=settings.MODEL_VERSION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS configuration
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Prometheus metrics setup
    setup_metrics(app)

    # Include API routes
    app.include_router(api_router)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        workers=settings.WORKERS if settings.APP_ENV == "production" else 1,
        reload=settings.DEBUG,
    )
