"""Tables of data-model.md. Postgres is the source of truth; money is numeric, times are UTC."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )
    type_annotation_map = {
        str: Text,
        datetime: DateTime(timezone=True),
        date: Date,
        Decimal: Numeric,
        dict[str, Any]: JSONB,
        list[Any]: JSONB,
    }


Id = String(32)


def pk() -> Mapped[str]:
    return mapped_column(Id, primary_key=True, default=new_id)


def fk(target: str, **kw: Any) -> Mapped[str]:
    return mapped_column(Id, ForeignKey(target, ondelete="CASCADE"), index=True, **kw)


class Experiment(Base):
    __tablename__ = "experiment"
    id: Mapped[str] = pk()
    article_hash: Mapped[str]
    title: Mapped[str]
    mode: Mapped[str]
    run_config: Mapped[dict[str, Any]]
    provenance: Mapped[dict[str, Any]]
    shared_manifest_hash: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now, index=True)


class Branch(Base):
    __tablename__ = "branch"
    __table_args__ = (
        UniqueConstraint("experiment_id", "kind", "model_config", "repetition"),
        CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name="rating_range"),
    )
    id: Mapped[str] = pk()
    experiment_id: Mapped[str] = fk("experiment.id")
    kind: Mapped[str]
    model_config: Mapped[dict[str, Any]]
    repetition: Mapped[int] = mapped_column(default=1)
    run_order: Mapped[int] = mapped_column(default=0)
    thread_id: Mapped[str] = mapped_column(unique=True)
    status: Mapped[str]
    limits: Mapped[dict[str, Any]]
    stop_reason: Mapped[str | None]
    turns_used: Mapped[int] = mapped_column(default=0)
    spent_usd: Mapped[Decimal] = mapped_column(default=Decimal(0))
    reserved_usd: Mapped[Decimal] = mapped_column(default=Decimal(0))
    working_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    assistance: Mapped[dict[str, Any]] = mapped_column(default=dict)
    rating: Mapped[int | None]
    rating_note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    # Set on a re-run: {"branch_id", "step"} of where it was taken from, and the copied row ids.
    fork: Mapped[dict[str, Any] | None]


class NodeRun(Base):
    """One entry into a graph node. Attempts cover only nodes that do work, so not pauses."""

    __tablename__ = "node_run"
    __table_args__ = (UniqueConstraint("branch_id", "node", "ordinal"),)
    id: Mapped[str] = pk()
    branch_id: Mapped[str] = fk("branch.id")
    node: Mapped[str]
    ordinal: Mapped[int]
    status: Mapped[str]
    error: Mapped[dict[str, Any] | None]
    started_at: Mapped[datetime] = mapped_column(default=now)
    ended_at: Mapped[datetime | None]


class Attempt(Base):
    __tablename__ = "attempt"
    id: Mapped[str] = pk()
    branch_id: Mapped[str] = fk("branch.id")
    step: Mapped[str]
    ordinal: Mapped[int]
    status: Mapped[str]
    error: Mapped[dict[str, Any] | None]
    correlation_id: Mapped[str]
    queued_at: Mapped[datetime | None]
    started_at: Mapped[datetime] = mapped_column(default=now)
    ended_at: Mapped[datetime | None]


class Call(Base):
    __tablename__ = "call"
    id: Mapped[str] = pk()
    attempt_id: Mapped[str] = fk("attempt.id")
    branch_id: Mapped[str] = fk("branch.id")
    call_key: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    provider: Mapped[str]
    requested_model: Mapped[str]
    served_model: Mapped[str | None]
    provider_request_id: Mapped[str | None]
    status: Mapped[str]
    intent_at: Mapped[datetime] = mapped_column(default=now)
    ended_at: Mapped[datetime | None]
    request_hash: Mapped[str]
    response_hash: Mapped[str | None]
    reserved_usd: Mapped[Decimal] = mapped_column(default=Decimal(0))
    latency_ms: Mapped[int | None]
    error: Mapped[dict[str, Any] | None]
    retry_authorized: Mapped[bool] = mapped_column(Boolean, default=False)


class CallUsage(Base):
    __tablename__ = "call_usage"
    call_id: Mapped[str] = mapped_column(
        Id, ForeignKey("call.id", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    model: Mapped[str]
    input_tokens: Mapped[int | None]
    cache_read_tokens: Mapped[int | None]
    cache_write_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    reasoning_tokens: Mapped[int | None]
    characters: Mapped[int | None]
    audio_seconds: Mapped[Decimal | None]
    searches: Mapped[int | None]
    raw: Mapped[dict[str, Any]] = mapped_column(default=dict)
    cost_native: Mapped[Decimal | None]
    currency: Mapped[str | None]
    cost_usd: Mapped[Decimal | None]
    fx_rate: Mapped[Decimal | None]
    price_version: Mapped[str | None]


class Artifact(Base):
    __tablename__ = "artifact"
    hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    media_type: Mapped[str]
    uri: Mapped[str]
    bytes: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(default=now)


class AttemptArtifact(Base):
    __tablename__ = "attempt_artifact"
    attempt_id: Mapped[str] = mapped_column(
        Id, ForeignKey("attempt.id", ondelete="CASCADE"), primary_key=True
    )
    artifact_hash: Mapped[str] = mapped_column(
        String(64), ForeignKey("artifact.hash"), primary_key=True
    )
    role: Mapped[str] = mapped_column(primary_key=True)


class Pause(Base):
    __tablename__ = "pause"
    __table_args__ = (UniqueConstraint("branch_id", "kind", "input_hash"),)
    id: Mapped[str] = pk()
    branch_id: Mapped[str] = fk("branch.id")
    kind: Mapped[str]
    checkpoint_id: Mapped[str | None]
    input_hash: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    resolved_at: Mapped[datetime | None]


class Approval(Base):
    __tablename__ = "approval"
    id: Mapped[str] = pk()
    experiment_id: Mapped[str] = fk("experiment.id")
    branch_id: Mapped[str] = fk("branch.id")
    pause_id: Mapped[str] = mapped_column(
        Id, ForeignKey("pause.id", ondelete="CASCADE"), unique=True
    )
    checkpoint_id: Mapped[str | None]
    artifact_hash: Mapped[str | None]
    decision: Mapped[dict[str, Any]]
    decision_hash: Mapped[str]
    edit_hash: Mapped[str | None]
    client: Mapped[str]
    decided_at: Mapped[datetime] = mapped_column(default=now)


class PlanVersion(Base):
    __tablename__ = "plan_version"
    __table_args__ = (UniqueConstraint("branch_id", "version"),)
    id: Mapped[str] = pk()
    branch_id: Mapped[str] = fk("branch.id")
    version: Mapped[int]
    artifact_hash: Mapped[str]
    parent_hash: Mapped[str | None]
    author: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=now)


class Narration(Base):
    __tablename__ = "narration"
    __table_args__ = (UniqueConstraint("branch_id", "version"),)
    id: Mapped[str] = pk()
    branch_id: Mapped[str] = fk("branch.id")
    approval_pause_id: Mapped[str | None] = mapped_column(
        Id,
        ForeignKey("pause.id", ondelete="CASCADE"),
        unique=True,
    )
    version: Mapped[int]
    plan_version_id: Mapped[str] = fk("plan_version.id")
    audio_hash: Mapped[str]
    raw_audio_hash: Mapped[str]
    timings_hash: Mapped[str]
    voice: Mapped[dict[str, Any]]
    duration_s: Mapped[Decimal]
    status: Mapped[str]
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)


class ResearchAddition(Base):
    __tablename__ = "research_addition"
    __table_args__ = (UniqueConstraint("branch_id", "claim", "source_url"),)
    id: Mapped[str] = pk()
    branch_id: Mapped[str] = fk("branch.id")
    claim: Mapped[str]
    source_url: Mapped[str]
    snippet: Mapped[str]
    decision: Mapped[str] = mapped_column(default="pending")
    created_at: Mapped[datetime] = mapped_column(default=now)


class GateResult(Base):
    __tablename__ = "gate_result"
    id: Mapped[str] = pk()
    attempt_id: Mapped[str] = fk("attempt.id")
    gate: Mapped[str]
    policy_version: Mapped[str]
    passed: Mapped[bool]
    detail: Mapped[dict[str, Any]]
    artifact_hash: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)


class ReviewFinding(Base):
    __tablename__ = "review_finding"
    id: Mapped[str] = pk()
    attempt_id: Mapped[str] = fk("attempt.id")
    round: Mapped[int]
    severity: Mapped[str]
    text: Mapped[str]
    frame: Mapped[int | None]
    resolved: Mapped[bool] = mapped_column(default=False)


class Video(Base):
    __tablename__ = "video"
    id: Mapped[str] = pk()
    branch_id: Mapped[str] = fk("branch.id", unique=True)
    artifact_hash: Mapped[str]
    narration_id: Mapped[str] = fk("narration.id")
    provenance: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Job(Base):
    __tablename__ = "job"
    __table_args__ = (
        Index(
            "uq_job_active_branch",
            "branch_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )
    id: Mapped[str] = pk()
    experiment_id: Mapped[str] = fk("experiment.id")
    branch_id: Mapped[str] = fk("branch.id")
    status: Mapped[str] = mapped_column(default="queued", index=True)
    cancel_requested: Mapped[bool] = mapped_column(server_default=text("false"))
    lease_owner: Mapped[str | None]
    lease_expires_at: Mapped[datetime | None]
    heartbeat_at: Mapped[datetime | None]
    fence_token: Mapped[int] = mapped_column(default=0)
    attempts: Mapped[int] = mapped_column(default=0)
    queued_at: Mapped[datetime] = mapped_column(default=now)


class Price(Base):
    __tablename__ = "price"
    __table_args__ = (UniqueConstraint("version", "model", "unit", "effective_from", "window"),)
    id: Mapped[str] = pk()
    version: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    unit: Mapped[str]
    amount: Mapped[Decimal]
    currency: Mapped[str]
    effective_from: Mapped[date]
    effective_to: Mapped[date | None]
    window: Mapped[dict[str, Any] | None]


class Readiness(Base):
    """Which keys the worker holds, as booleans. Never values."""

    __tablename__ = "readiness"
    registry_digest: Mapped[str] = mapped_column(primary_key=True)
    present: Mapped[dict[str, Any]]
    updated_at: Mapped[datetime] = mapped_column(default=now)


class Event(Base):
    """Status changes in order, so an event stream can resume from Last-Event-ID (FR-047)."""

    __tablename__ = "event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = fk("experiment.id")
    branch_id: Mapped[str] = fk("branch.id")
    status: Mapped[str]
    at: Mapped[datetime] = mapped_column(default=now)
