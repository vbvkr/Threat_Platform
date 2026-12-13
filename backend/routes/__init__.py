
"""
THREATPLATFORM - Routes Package
"""

from .investigation import router as investigation_router
from .prediction import router as prediction_router
from .reports import router as reports_router

__all__ = [
    "investigation_router",
    "prediction_router",
    "reports_router",
]
