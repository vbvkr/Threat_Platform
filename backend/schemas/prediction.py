
"""
THREATPLATFORM - Prediction Schemas

Defines validation and response structures for:
- Single traffic predictions
- Batch traffic predictions
- Individual prediction results
- Random Forest model information
"""

from typing import Dict, List

from pydantic import BaseModel, Field, ConfigDict


class PredictionRequest(BaseModel):
    """Input structure for a single network traffic prediction."""

    features: Dict[str, float] = Field(
        ...,
        description="Network traffic features required by the trained model",
    )


class BatchPredictionRequest(BaseModel):
    """Input structure for multiple network traffic predictions."""

    records: List[Dict[str, float]] = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="List of network traffic feature records",
    )


class PredictionResult(BaseModel):
    """Result of an individual traffic prediction."""

    record: int = Field(..., ge=1)

    prediction: str

    traffic_type: str = Field(
        ...,
        description="Benign or Malicious",
    )

    confidence: float = Field(
        ...,
        ge=0,
        le=1,
    )


class SinglePredictionResponse(BaseModel):
    """Response for a single prediction."""

    success: bool
    record: int
    prediction: str
    traffic_type: str
    confidence: float


class BatchPredictionResponse(BaseModel):
    """Response for batch traffic predictions."""

    success: bool

    total_records: int = Field(..., ge=0)

    malicious_count: int = Field(..., ge=0)

    benign_count: int = Field(..., ge=0)

    risk_score: float = Field(
        ...,
        ge=0,
        le=100,
    )

    predictions: List[PredictionResult] = Field(
        default_factory=list
    )


class ModelInformationResponse(BaseModel):
    """Information about the loaded Random Forest model."""

    model_name: str

    model_type: str

    status: str

    total_features: int = Field(..., ge=0)

    features: List[str]

    total_classes: int = Field(..., ge=0)

    classes: List[str]

    benign_class: str

    model_config = ConfigDict(from_attributes=True)
