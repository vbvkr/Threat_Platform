"""Investigations and their per-flow predictions, carried over from the SQLite application."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JsonB, Timestamp, utcnow


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (
        CheckConstraint("total_flows >= 0", name="total_flows_non_negative"),
        CheckConstraint("malicious_count BETWEEN 0 AND total_flows", name="malicious_within_total"),
        CheckConstraint("risk_score BETWEEN 0 AND 100", name="risk_score_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    total_flows: Mapped[int] = mapped_column(default=0)
    malicious_count: Mapped[int] = mapped_column(default=0)
    risk_score: Mapped[float] = mapped_column(default=0.0)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    analysis_summary: Mapped[dict[str, Any] | None] = mapped_column(JsonB)

    flows: Mapped[list["Flow"]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan", passive_deletes=True
    )


class Flow(Base):
    """One stored prediction. `row` is the zero-based row index in the uploaded CSV."""

    __tablename__ = "flows"
    __table_args__ = (
        UniqueConstraint("investigation_id", "row"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        CheckConstraint('"row" >= 0', name="row_non_negative"),
        Index("ix_flows_investigation_prediction", "investigation_id", "prediction"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[int] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"))
    row: Mapped[int]
    prediction: Mapped[str]
    confidence: Mapped[float]
    features: Mapped[dict[str, Any] | None] = mapped_column(JsonB)
    model_version: Mapped[str | None]

    investigation: Mapped[Investigation] = relationship(back_populates="flows")
