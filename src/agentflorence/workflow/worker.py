"""Claims one job, advances its branch until it pauses or ends, and records how it ended."""

import socket
import time
import uuid
from collections.abc import Callable
from typing import Literal

from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import AgentFlorenceError, LimitReachedError, UnknownOutcomeError
from agentflorence.observability.aggregate import TERMINAL
from agentflorence.observability.logging import get_logger
from agentflorence.storage import models
from agentflorence.storage.queue import Claim, Queue
from agentflorence.storage.status import set_status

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
        self._set(claim, "running")
        try:
            result = self._advance(claim.branch_id)
        except LimitReachedError as error:
            self._set(claim, "stopped_limit", error.message)
        except UnknownOutcomeError as error:
            self._set(claim, "blocked_unknown_call", error.message)
        except Exception as error:
            reason = (
                error.message
                if isinstance(error, AgentFlorenceError)
                else f"internal error ({type(error).__name__})"
            )
            log.error(
                "branch failed",
                operation="worker.advance",
                correlation_id=claim.job_id,
                error=error,
            )
            self._set(claim, "failed", reason)
        else:
            self._set(claim, result)
        self.queue.finish(claim.job_id)
        if self._ended and self._status(claim) in TERMINAL:
            self._ended(claim)
        return True

    def _status(self, claim: Claim) -> str:
        with self._sessions() as session:
            return session.get_one(models.Branch, claim.branch_id).status

    def _set(self, claim: Claim, status: str, reason: str | None = None) -> None:
        with self._sessions.begin() as session:
            branch = session.get_one(models.Branch, claim.branch_id, with_for_update=True)
            # A decision can arrive between the pause and this write and queue the branch again.
            if status == "waiting" and branch.status == "queued":
                return
            set_status(session, branch, status, reason)

    def run_forever(self, idle_s: float = 0.5) -> None:
        while True:
            if not self.run_once():
                time.sleep(idle_s)


def main() -> None:
    from agentflorence.core.settings import Settings
    from agentflorence.observability.logging import configure_logging
    from agentflorence.storage.db import migrate
    from agentflorence.workflow.runner import make_worker
    from agentflorence.workflow.services import build_services

    settings = Settings()
    configure_logging()
    migrate(settings.database_url)
    make_worker(build_services(settings)).run_forever()


if __name__ == "__main__":
    main()
