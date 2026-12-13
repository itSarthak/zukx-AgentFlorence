"""Claims one job, advances its branch until it pauses or ends, and records how it ended."""

import socket
import time
import uuid
from collections.abc import Callable
from threading import Event, Thread
from typing import Literal

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import AgentFlorenceError, LimitReachedError, UnknownOutcomeError
from agentflorence.observability.aggregate import TERMINAL
from agentflorence.observability.logging import get_logger, redact
from agentflorence.storage import models
from agentflorence.storage.queue import LEASE, CancelledError, Claim, LeaseLostError, Queue, claimed

log = get_logger("worker")

# What a run of the graph ends in, when nothing was raised.
Result = Literal["waiting", "delivered", "done"]
Advance = Callable[[str], Result]


class Worker:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        advance: Advance,
        ended: Callable[[Claim], None] | None = None,
    ) -> None:
        self._sessions = sessions
        self._advance = advance
        self._ended = ended
        self.queue = Queue(sessions)
        self.name = f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"

    def run_once(self) -> bool:
        claim = self.queue.claim(self.name)
        if claim is None:
            return False
        stop = Event()
        heartbeat = Thread(target=self._heartbeat, args=(claim, stop), daemon=True)
        heartbeat.start()
        try:
            with claimed(claim):
                status, reason = self._run(claim)
            finished = self.queue.finish(claim, status, reason)
        finally:
            stop.set()
            heartbeat.join()
        if finished and self._ended and self._status(claim) in TERMINAL:
            self._ended(claim)
        return True

    def _run(self, claim: Claim) -> tuple[str | None, str | None]:
        try:
            return self._advance(claim.branch_id), None
        except (CancelledError, LeaseLostError):
            return None, None
        except LimitReachedError as error:
            return "stopped_limit", error.message
        except UnknownOutcomeError as error:
            return "blocked_unknown_call", error.message
        except Exception as error:
            reason = (
                redact(error.message)
                if isinstance(error, AgentFlorenceError)
                else f"internal error ({type(error).__name__})"
            )
            log.error(
                "branch failed",
                operation="worker.advance",
                correlation_id=claim.job_id,
                error=error,
            )
            return "failed", reason

    def _heartbeat(self, claim: Claim, stop: Event) -> None:
        while not stop.wait(LEASE.total_seconds() / 3):
            try:
                if not self.queue.heartbeat(claim):
                    return
            except Exception as error:
                log.error(
                    "worker heartbeat failed",
                    operation="worker.heartbeat",
                    correlation_id=claim.job_id,
                    error=error,
                )

    def _status(self, claim: Claim) -> str:
        with self._sessions() as session:
            return session.get_one(models.Branch, claim.branch_id).status

    def run_forever(self, idle_s: float = 0.5) -> None:
        while True:
            if not self.run_once():
                time.sleep(idle_s)


def publish_readiness(
    sessions: sessionmaker[Session],
    registry_digest: str,
    presence: dict[str, bool],
) -> None:
    with sessions.begin() as session:
        statement = insert(models.Readiness).values(
            registry_digest=registry_digest,
            present=presence,
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[models.Readiness.registry_digest],
                set_={"present": presence, "updated_at": models.now()},
            )
        )


def main() -> None:
    from agentflorence.core.settings import Settings
    from agentflorence.observability.logging import configure_logging
    from agentflorence.storage.db import migrate
    from agentflorence.workflow.runner import make_worker
    from agentflorence.workflow.services import build_services

    settings = Settings()
    configure_logging()
    migrate(settings.database_url)
    services = build_services(settings)
    presence = {
        name: settings.provider_mode == "live" and bool(value)
        for name, value in services.keys.items()
    }
    stop = Event()

    def refresh() -> None:
        while not stop.wait(30):
            try:
                publish_readiness(services.sessions, services.registry.digest, presence)
            except Exception as error:
                log.error(
                    "key readiness refresh failed",
                    operation="worker.readiness",
                    correlation_id=services.registry.digest,
                    error=error,
                )

    # Readiness stays current even when a single model request keeps the worker busy.
    publisher = Thread(target=refresh, daemon=True)
    try:
        publish_readiness(services.sessions, services.registry.digest, presence)
        publisher.start()
        make_worker(services).run_forever()
    finally:
        stop.set()
        if publisher.is_alive():
            publisher.join()
        services.close()


if __name__ == "__main__":
    main()
