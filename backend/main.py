
"""
THREATSCOPE - FastAPI Application

Main backend application entry point.

Registers:
- Investigation routes
- Prediction routes
- PDF report routes

Initialises:
- SQLite database
- Random Forest model
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from db import init_db

from services.predictor import predictor

from routes import (
    investigation_router,
    prediction_router,
    reports_router,
)


# ---------------------------------------------------------
# APPLICATION LIFECYCLE
# ---------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Initialise application resources during startup.
    """

    # Initialise SQLite tables.
    init_db()

    # Load the trained Random Forest model.
    try:
        predictor.load()
    except (FileNotFoundError, ValueError, ImportError) as exc:
        import logging
        logging.getLogger(__name__).error("Model unavailable: %s", exc)

    yield

    # No additional shutdown cleanup is currently required.


# ---------------------------------------------------------
# FASTAPI APPLICATION
# ---------------------------------------------------------

app = FastAPI(
    title="ThreatScope API",
    description=(
        "AI-Based Network Threat Detection and Investigation "
        "using a trained Random Forest classifier."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------
# CORS CONFIGURATION
# ---------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "http://127.0.0.1:8501",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------
# API ROUTE REGISTRATION
# ---------------------------------------------------------

app.include_router(
    investigation_router,
    prefix="/api",
)

app.include_router(
    prediction_router,
    prefix="/api",
)

app.include_router(
    reports_router,
    prefix="/api",
)


# ---------------------------------------------------------
# ROOT ENDPOINT
# ---------------------------------------------------------

@app.get(
    "/",
    tags=["System"],
    summary="API health check",
)
def root():
    """Return the current API and model status."""

    model_loaded = predictor.model is not None

    return {
        "name": "ThreatScope API",
        "description": "Network Threat Detection and Investigation",
        "version": "1.0.0",
        "status": "online",
        "model": {
            "name": predictor.model_name,
            "loaded": model_loaded,
            "total_features": len(predictor.features),
            "total_classes": len(predictor.classes),
        },
        "services": {
            "database": "configured",
            "prediction": (
                "available" if model_loaded else "unavailable"
            ),
        },
    }


# ---------------------------------------------------------
# DETAILED HEALTH ENDPOINT
# ---------------------------------------------------------

@app.get(
    "/health",
    tags=["System"],
    summary="Detailed backend health check",
)
def health():
    """Return detailed backend readiness information."""

    model_loaded = predictor.model is not None

    return {
        "status": "healthy" if model_loaded else "degraded",
        "api": "online",
        "model_loaded": model_loaded,
        "model_name": predictor.model_name,
        "total_features": len(predictor.features),
        "supported_classes": predictor.classes,
    }
