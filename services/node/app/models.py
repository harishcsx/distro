from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from services.common.db import Base, utcnow


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Study(Base):
    """A local study. Never leaves this node."""

    __tablename__ = "studies"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    accession: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    source: Mapped[str] = mapped_column(String(20))  # incoming | upload
    image_path: Mapped[str] = mapped_column(String(300))
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sex: Mapped[str | None] = mapped_column(String(4), nullable=True)
    view: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="unread")  # unread | in_progress | signed
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    assigned_to: Mapped[str] = mapped_column(String(80), default="")
    ai_json: Mapped[str] = mapped_column(Text, default="")
    ai_version: Mapped[str] = mapped_column(String(40), default="")
    urgency: Mapped[int] = mapped_column(Integer, default=0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    top_finding: Mapped[str] = mapped_column(String(40), default="")
    top_probability: Mapped[float] = mapped_column(Float, default=0.0)
    quality_issues: Mapped[str] = mapped_column(Text, default="")
    ood: Mapped[bool] = mapped_column(Boolean, default=False)


class Correction(Base):
    __tablename__ = "corrections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    study_id: Mapped[str] = mapped_column(ForeignKey("studies.id"))
    label: Mapped[str] = mapped_column(String(40))
    verdict: Mapped[str] = mapped_column(String(10))  # agree | disagree | added
    ai_positive: Mapped[bool] = mapped_column(Boolean)
    ai_probability: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(Text, default="")
    region_json: Mapped[str] = mapped_column(Text, default="")
    doctor: Mapped[str] = mapped_column(String(80))
    ai_version: Mapped[str] = mapped_column(String(40))
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    used_in_round: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    study_id: Mapped[str] = mapped_column(ForeignKey("studies.id"))
    doctor: Mapped[str] = mapped_column(String(80))
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ai_version: Mapped[str] = mapped_column(String(40))
    ai_findings_json: Mapped[str] = mapped_column(Text)
    final_findings_json: Mapped[str] = mapped_column(Text)
    changes_json: Mapped[str] = mapped_column(Text)
    impression: Mapped[str] = mapped_column(Text)
    ai_impression: Mapped[str] = mapped_column(Text)


class OutboundLog(Base):
    __tablename__ = "outbound_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    kind: Mapped[str] = mapped_column(String(40))
    destination: Mapped[str] = mapped_column(String(200))
    bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    round: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20))  # sent | blocked
    note: Mapped[str] = mapped_column(Text, default="")


class RoundLog(Base):
    __tablename__ = "round_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    round: Mapped[int] = mapped_column(Integer)
    phase: Mapped[str] = mapped_column(String(20))  # fit | evaluate
    metrics_json: Mapped[str] = mapped_column(Text)


class KV(Base):
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class InferenceLog(Base):
    __tablename__ = "inference_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    study_id: Mapped[str] = mapped_column(String(32))
    model_version: Mapped[str] = mapped_column(String(40))
    mean_intensity: Mapped[float] = mapped_column(Float)
    embedding_proj: Mapped[float] = mapped_column(Float)
    positives_json: Mapped[str] = mapped_column(Text)
    latency_ms: Mapped[int] = mapped_column(Integer)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | done | failed
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str] = mapped_column(Text, default="")
    requested_by: Mapped[str] = mapped_column(String(80))
