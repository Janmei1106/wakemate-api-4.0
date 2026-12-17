"""LINE binding tables. Existing account and recommendation tables stay unchanged."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class LineBinding(Base):
    __tablename__ = "line_bindings"

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    line_user_id = Column(String(64), nullable=False, unique=True, index=True)
    enabled = Column(Boolean, nullable=False, default=True)
    disabled_by_user = Column(Boolean, nullable=False, default=False)
    language_code = Column(String(8), nullable=False, default="zh")
    linked_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class LineBindState(Base):
    __tablename__ = "line_bind_states"

    state = Column(String(64), primary_key=True)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    language_code = Column(String(8), nullable=False, default="zh")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)


class LineDelivery(Base):
    __tablename__ = "line_deliveries"
    __table_args__ = (UniqueConstraint("user_id", "reminder_key", name="uq_line_delivery_reminder"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    reminder_key = Column(String(80), nullable=False)
    recommendation_id = Column(Integer, nullable=True)
    run_id = Column(UUID(as_uuid=True), nullable=True)
    recommended_timing = Column(DateTime(timezone=True), nullable=False)
    recommended_amount = Column(Integer, nullable=False)
    status = Column(String(32), nullable=False)
    detail = Column(String(200), nullable=True)
    retry_key = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    sent_at = Column(DateTime(timezone=True), nullable=True)


class LineQuotaSnapshot(Base):
    __tablename__ = "line_quota_snapshots"

    id = Column(Integer, primary_key=True)
    checked_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    quota_type = Column(String(32), nullable=True)
    quota_value = Column(Integer, nullable=True)
    consumption = Column(Integer, nullable=True)
    remaining = Column(Integer, nullable=True)
    note = Column(String(120), nullable=True)
