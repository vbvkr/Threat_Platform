"""Packet captures, monitoring sessions and extracted network flows."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JsonB, Timestamp, utcnow
from app.models.datasets import StoredFile


class Capture(Base):
    __tablename__ = "captures"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'processing', 'ready', 'failed')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stored_files.id", ondelete="RESTRICT"), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    status_message: Mapped[str | None]
    packet_count: Mapped[int | None] = mapped_column(BigInteger)
    flow_count: Mapped[int | None]
    first_packet_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_packet_at: Mapped[datetime | None] = mapped_column(Timestamp)
    details: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)

    file: Mapped[StoredFile] = relationship(lazy="joined")


class MonitoringSession(Base):
    """A live capture or an offline replay. Both use the same flow pipeline."""

    __tablename__ = "monitoring_sessions"
    __table_args__ = (
        CheckConstraint("kind IN ('live', 'replay')", name="kind_valid"),
        CheckConstraint("status IN ('pending', 'running', 'completed', 'stopped', 'failed')", name="status_valid"),
        CheckConstraint("(kind = 'replay') = (capture_id IS NOT NULL)", name="replay_has_capture"),
        # One live capture at a time, enforced by the database as well.
        Index("uq_monitoring_sessions_one_live", "kind", unique=True,
              postgresql_where=text("kind = 'live' AND status = 'running'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    interface: Mapped[str | None] = mapped_column(String(200))
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    settings: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    statistics: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    error_message: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(Timestamp)
    ended_at: Mapped[datetime | None] = mapped_column(Timestamp)


class NetworkFlow(Base):
    """A bidirectional flow from a capture analysis (no session), a replay or live monitoring."""

    __tablename__ = "network_flows"
    __table_args__ = (
        CheckConstraint("capture_id IS NOT NULL OR session_id IS NOT NULL", name="has_source"),
        CheckConstraint("src_port BETWEEN 0 AND 65535 AND dst_port BETWEEN 0 AND 65535", name="ports_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("monitoring_sessions.id", ondelete="CASCADE"), index=True
    )
    src_ip: Mapped[str] = mapped_column(INET, index=True)
    dst_ip: Mapped[str] = mapped_column(INET, index=True)
    src_port: Mapped[int | None]
    dst_port: Mapped[int | None]
    protocol: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(Timestamp, index=True)
    ended_at: Mapped[datetime] = mapped_column(Timestamp)
    duration_us: Mapped[int] = mapped_column(BigInteger)
    fwd_packets: Mapped[int] = mapped_column(BigInteger)
    bwd_packets: Mapped[int] = mapped_column(BigInteger)
    fwd_bytes: Mapped[int] = mapped_column(BigInteger)  # transport payload
    bwd_bytes: Mapped[int] = mapped_column(BigInteger)
    wire_bytes: Mapped[int] = mapped_column(BigInteger)
    termination: Mapped[str] = mapped_column(String(24))
    complete: Mapped[bool]
    # Why the flow was not given to a model; null when it was eligible.
    not_scored_reason: Mapped[str | None] = mapped_column(String(40))
    features: Mapped[dict[str, Any] | None] = mapped_column(JsonB)
    observations: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)  # TCP flags, TTLs, port hint
