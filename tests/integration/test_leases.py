from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.storage import models
from agentflorence.storage.ledger import Ledger
from agentflorence.storage.queue import LeaseLostError, Queue, claimed
from tests.support.harness import Harness, build_harness

pytestmark = pytest.mark.integration


def test_expired_job_is_reclaimed_and_the_old_fence_is_refused(
    app: Harness, sessions: sessionmaker[Session]
) -> None:
    app.start()
    queue = Queue(sessions)
    first = queue.claim("old")
    assert first is not None
    assert queue.claim("new") is None
    with sessions.begin() as session:
        session.get_one(models.Job, first.job_id).lease_expires_at = datetime.now(UTC) - timedelta(
            seconds=1
        )
    second = queue.claim("new")
    assert second is not None and second.job_id == first.job_id
    assert second.fence_token > first.fence_token
    assert not queue.heartbeat(first)
    assert not queue.finish(first)
    with claimed(first), pytest.raises(LeaseLostError):
        Ledger(sessions).begin(
            branch_id=first.branch_id,
            attempt_id="stale-attempt",
            base_key="call",
            kind="llm",
            provider="fake",
            model="fake",
            request_hash="hash",
            quote_usd=Decimal("0.01"),
        )
    assert queue.heartbeat(second)
    assert queue.finish(second)


def test_cancel_and_resume_preserve_the_pause_across_a_restart(
    app: Harness, database_url: str, tmp_path: Path
) -> None:
    run = app.start()
    app.drain()
    pause = app.open_pause(run)
    branch_id = app.branch(run)["id"]
    app.web.cancel(branch_id)
    assert app.branch(run)["status"] == "cancelled"
    app.services.close()
    restarted = build_harness(database_url, tmp_path)
    try:
        restarted.client.resume(branch_id)
        restarted.drain()
        assert restarted.branch(run)["status"] == "waiting"
        assert restarted.open_pause(run) == pause
        restarted.pick(run)
        assert restarted.open_pause(run)["kind"] == "approval"
    finally:
        restarted.services.close()
