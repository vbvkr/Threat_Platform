"""ThreatPlatform API application.

New endpoints live under /api/v1. The original investigation, prediction and report
routes stay under /api so the Streamlit interface keeps working until Phase 4.
"""

import logging
from contextlib import asynccontextmanager

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1 import analysis, cases, datasets, detection, inference, jobs, ml, network, operations, registry
from app.core.config import BACKEND_DIR, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import LocalRequestGuardMiddleware, RequestContextMiddleware
from app.core.storage import ensure_areas
from app.database.session import get_engine
from app.services import monitoring
from app.workers.manager import JobManager
from routes import investigation_router, prediction_router, reports_router
from services.predictor import predictor

logger = logging.getLogger(__name__)


def check_migrations() -> None:
    """Refuse to run against a database that does not match the code."""
    expected = ScriptDirectory.from_config(Config(BACKEND_DIR / "alembic.ini")).get_current_head()
    with get_engine().connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    if current != expected:
        raise RuntimeError(
            f"Database revision is {current}, expected {expected}. Run: python -m alembic upgrade head (in backend)"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    check_migrations()
    ensure_areas()
    try:
        predictor.load()
    except (FileNotFoundError, ValueError, ImportError) as exc:
        logger.error("Legacy model unavailable: %s", exc)
    monitoring.close_abandoned()
    manager = JobManager() if settings.jobs_enabled else None
    if manager:
        manager.start()
    yield
    monitoring.manager.shutdown()
    if manager:
        manager.stop()
    get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ThreatPlatform API",
        description="AI-Powered Network Threat Detection, Investigation and Intelligence Platform",
        version="1.0.0",
        lifespan=lifespan,
    )
    # Added last runs first: context -> host check -> CORS -> request guard -> routes.
    app.add_middleware(
        LocalRequestGuardMiddleware,
        allowed_origins=settings.cors_origin_list,
        # Multipart framing needs a little more than the file itself.
        max_body_bytes=max(settings.max_upload_bytes, settings.max_capture_mb * 1024 * 1024) + 1024 * 1024,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
        expose_headers=["X-Request-ID", "Content-Disposition", "X-Export-Truncated"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    for module in (datasets, registry, jobs, ml, inference, network, detection, cases, analysis, operations):
        app.include_router(module.router, prefix="/api/v1")
    for router in (investigation_router, prediction_router, reports_router):
        app.include_router(router, prefix="/api")

    @app.get("/", tags=["System"], summary="API and legacy model status")
    def root():
        loaded = predictor.model is not None
        return {
            "name": "ThreatPlatform API",
            "status": "online",
            "model": {
                "name": predictor.model_name,
                "loaded": loaded,
                "synthetic_training_data": bool(predictor.metadata.get("synthetic")),
                "total_features": len(predictor.features),
                "total_classes": len(predictor.classes),
            },
        }

    @app.get("/health", tags=["System"], summary="Readiness of the API, database and legacy model")
    def health():
        with get_engine().connect() as connection:
            connection.exec_driver_sql("SELECT 1")
        loaded = predictor.model is not None
        return {
            "status": "healthy" if loaded else "degraded",
            "api": "online",
            "database": "online",
            "model_loaded": loaded,
            "model_name": predictor.model_name,
            "total_features": len(predictor.features),
            "supported_classes": predictor.classes,
        }

    return app


app = create_app()
