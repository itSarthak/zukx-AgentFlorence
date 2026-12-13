"""Recover the production graph from persisted state after killing the worker."""

import multiprocessing
from datetime import UTC, datetime, timedelta
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from agentflorence.storage import models
from tests.support.harness import Harness, build_harness

pytestmark = [pytest.mark.integration, pytest.mark.e2e]


def _run_until_finished_call(database_url: str, tmp_path: Path, channel: Connection) -> None:
    app = build_harness(database_url, tmp_path)
    ledger = app.services.paid.ledger
    finish = ledger.finish

    def stop_before_checkpoint(call_id: str, **kwargs: Any) -> None:
        finish(call_id, **kwargs)
        with app.services.sessions() as session:
            call = session.get_one(models.Call, call_id)
            attempt = session.get_one(models.Attempt, call.attempt_id)
        if call.kind == "llm" and attempt.step == "scene":
            channel.send(call.call_key)
            channel.recv()  # Hold the worker at the crash boundary until the parent kills it.

    ledger.finish = stop_before_checkpoint  # type: ignore[method-assign]
    app.worker.run_once()


def test_restart_replays_the_finished_scene_writer_call(
    app: Harness, database_url: str, tmp_path: Path
) -> None:
    run = app.start()
    app.drain()
    app.pick(run)
    pause = app.open_pause(run)
    app.web.approve(pause["id"], pause["input_hash"])

    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=_run_until_finished_call, args=(database_url, tmp_path, child))
    worker.start()
    child.close()
    try:
        assert parent.poll(30), "the worker never reached the crash boundary"
        scene_key = parent.recv()
        assert ":scene:" in scene_key
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join(timeout=10)
        parent.close()
        worker.close()

    with app.services.sessions.begin() as session:
        job = session.scalars(select(models.Job).where(models.Job.status == "running")).one()
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        sent_before = set(session.scalars(select(models.Call.call_key)))
        assert scene_key in sent_before

    restarted = build_harness(database_url, tmp_path)
    try:
        restarted.drain()
        assert restarted.branch(run)["status"] == "delivered"
        assert sent_before.isdisjoint(request.call_key for request in restarted.llm.requests)
    finally:
        restarted.services.close()
