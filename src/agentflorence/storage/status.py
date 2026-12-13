"""A status change and its event are written together, so a stream never misses one."""

from sqlalchemy.orm import Session

from agentflorence.storage import models


def set_status(
    session: Session, branch: models.Branch, status: str, stop_reason: str | None = None
) -> None:
    branch.status = status
    branch.stop_reason = stop_reason
    session.add(
        models.Event(experiment_id=branch.experiment_id, branch_id=branch.id, status=status)
    )
