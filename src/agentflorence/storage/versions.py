"""Plan versions and frozen narration: what was approved never changes underneath a run."""

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentflorence.storage import models


def latest_plan(session: Session, branch_id: str) -> models.PlanVersion | None:
    return session.scalar(
        select(models.PlanVersion)
        .where(models.PlanVersion.branch_id == branch_id)
        .order_by(models.PlanVersion.version.desc())
        .limit(1)
    )


def add_plan_version(
    session: Session, branch_id: str, artifact_hash: str, author: str
) -> models.PlanVersion:
    """A changed plan is a new version with a parent; the same plan again is not."""
    previous = latest_plan(session, branch_id)
    if previous and previous.artifact_hash == artifact_hash:
        return previous
    row = models.PlanVersion(
        branch_id=branch_id,
        version=previous.version + 1 if previous else 1,
        artifact_hash=artifact_hash,
        parent_hash=previous.artifact_hash if previous else None,
        author=author,
    )
    session.add(row)
    session.flush()
    return row


def add_narration(
    session: Session,
    *,
    branch_id: str,
    plan_version_id: str,
    audio_hash: str,
    raw_audio_hash: str,
    timings_hash: str,
    voice: dict[str, Any],
    duration_s: float,
    status: str,
    reason: str | None = None,
) -> models.Narration:
    existing = session.scalar(
        select(models.Narration).where(
            models.Narration.branch_id == branch_id,
            models.Narration.plan_version_id == plan_version_id,
            models.Narration.audio_hash == audio_hash,
            models.Narration.status == status,
        )
    )
    if existing:
        return existing
    count = session.scalar(
        select(func.count())
        .select_from(models.Narration)
        .where(models.Narration.branch_id == branch_id)
    )
    row = models.Narration(
        branch_id=branch_id,
        version=(count or 0) + 1,
        plan_version_id=plan_version_id,
        audio_hash=audio_hash,
        raw_audio_hash=raw_audio_hash,
        timings_hash=timings_hash,
        voice=voice,
        duration_s=Decimal(f"{duration_s:.3f}"),
        status=status,
        reason=reason,
    )
    session.add(row)
    session.flush()
    return row


def frozen_narration(
    session: Session, experiment_id: str, branch_id: str
) -> models.Narration | None:
    """A scene-writer branch uses the shared branch's frozen narration; it is not copied."""
    return session.scalar(
        select(models.Narration)
        .join(models.Branch, models.Branch.id == models.Narration.branch_id)
        .where(
            models.Branch.experiment_id == experiment_id,
            models.Narration.status == "frozen",
            (models.Branch.id == branch_id) | (models.Branch.kind == "shared"),
        )
        .order_by(models.Narration.created_at.desc())
        .limit(1)
    )
