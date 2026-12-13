
"""
THREATSCOPE - SQLAlchemy Database Models

Defines:
- Investigation
- Flow

Stores investigation summaries and individual
network traffic prediction records.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    DateTime,
    ForeignKey,
    JSON,
)

from sqlalchemy.orm import declarative_base, relationship


# ---------------------------------------------------------
# DECLARATIVE BASE
# ---------------------------------------------------------

Base = declarative_base()


# ---------------------------------------------------------
# INVESTIGATION MODEL
# ---------------------------------------------------------

class Investigation(Base):
    """Represents an uploaded network traffic investigation."""

    __tablename__ = "investigations"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    filename = Column(
        String,
        nullable=False,
    )

    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    total_flows = Column(
        Integer,
        default=0,
    )

    malicious_count = Column(
        Integer,
        default=0,
    )

    risk_score = Column(
        Float,
        default=0.0,
    )

    breakdown = Column(
        JSON,
        default=dict,
    )

    analysis_summary = Column(JSON, nullable=True)

    # One investigation can contain multiple flow records.
    flows = relationship(
        "Flow",
        back_populates="investigation",
        cascade="all, delete-orphan",
    )


# ---------------------------------------------------------
# FLOW MODEL
# ---------------------------------------------------------

class Flow(Base):
    """Represents a stored network traffic prediction."""

    __tablename__ = "flows"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    investigation_id = Column(
        Integer,
        ForeignKey(
            "investigations.id",
            ondelete="CASCADE",
        ),
        index=True,
        nullable=False,
    )

    # Zero-based row index from the uploaded CSV.
    row = Column(
        Integer,
        nullable=False,
    )

    prediction = Column(
        String,
        nullable=False,
        index=True,
    )

    confidence = Column(
        Float,
        nullable=False,
    )

    features = Column(JSON, nullable=True)
    model_version = Column(String, nullable=True)

    # Connect each flow record to its investigation.
    investigation = relationship(
        "Investigation",
        back_populates="flows",
    )
