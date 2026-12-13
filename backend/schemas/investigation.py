
"""
THREATPLATFORM - Investigation Schemas

Defines validation and response structures for:
- Investigation summaries
- Investigation details
- Network flow predictions
- CSV upload responses
"""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, ConfigDict


class InvestigationBase(BaseModel):
    """Common investigation information."""

    filename: str = Field(
        ...,
        description="Name of the uploaded CSV dataset",
    )

    total_flows: int = Field(
        ...,
        ge=0,
        description="Total number of analysed network flows",
    )

    malicious_count: int = Field(
        ...,
        ge=0,
        description="Number of flows classified as malicious",
    )

    risk_score: float = Field(
        ...,
        ge=0,
        le=100,
        description="Percentage of malicious predictions",
    )

    breakdown: Dict[str, int] = Field(
        default_factory=dict,
        description="Prediction counts grouped by attack category",
    )


class InvestigationResponse(InvestigationBase):
    """Complete investigation summary."""

    id: int
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class InvestigationDetailResponse(BaseModel):
    """Detailed investigation response."""

    investigation: InvestigationResponse
    flows: List["FlowResponse"] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class FlowResponse(BaseModel):
    """Individual stored network flow prediction."""

    row: int = Field(
        ...,
        ge=0,
        description="Zero-based row index in the uploaded CSV",
    )

    prediction: str = Field(
        ...,
        description="Predicted network traffic category",
    )

    confidence: float = Field(
        ...,
        ge=0,
        le=1,
        description="Maximum predicted class probability",
    )

    model_config = ConfigDict(from_attributes=True)


class InvestigationUploadResponse(InvestigationResponse):
    """Response returned after successful CSV analysis."""

    stored_flow_records: int = Field(
        ...,
        ge=0,
    )

    message: str


class InvestigationListResponse(BaseModel):
    """Investigation history response."""

    investigations: List[InvestigationResponse] = Field(
        default_factory=list
    )

    total: int = Field(default=0, ge=0)


class InvestigationDeleteResponse(BaseModel):
    """Investigation deletion response."""

    success: bool
    message: str
    investigation_id: int
