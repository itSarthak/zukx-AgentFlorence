"""The call journal: intent is committed before a request leaves, outcome after (FR-039, FR-040)."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import (
    CorruptArtifactError,
    LimitReachedError,
    PriceMissingError,
    ProviderError,
    UnknownOutcomeError,
)
from agentflorence.core.run_config import Limits
from agentflorence.core.usage import UsageLine
from agentflorence.storage import models
from agentflorence.storage.queue import lock_branch


@dataclass(frozen=True)
class UsageRecord:
    line: UsageLine
    cost_native: Decimal | None
    currency: str | None
    cost_usd: Decimal | None
    fx_rate: Decimal | None
    price_version: str | None


@dataclass(frozen=True)
class Begun:
    call_id: str
    replay_hash: str | None = None
    call_key: str = ""
    deadline_at: float = 0.0


class Ledger:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def begin(
        self,
        *,
        branch_id: str,
        attempt_id: str,
        base_key: str,
        kind: str,
        provider: str,
        model: str,
        request_hash: str,
        quote_usd: Decimal | Callable[[], Decimal | None],
        repeatable: bool = False,
        auto_retries: Callable[[str], int] | None = None,
    ) -> Begun:
        """Return the stored result of a finished call, or commit the intent to make one."""
        problem: Exception
        with self._sessions.begin() as session:
            # The branch row serialises admissions, so two calls cannot claim one budget.
            branch = lock_branch(session, branch_id)
            retry = 0
            transient_retries = 0
            while True:
                key = f"{base_key}:r{retry}"
                call = session.scalar(select(models.Call).where(models.Call.call_key == key))
                if call is None:
                    break
                can_repeat = repeatable and call.reserved_usd == 0
                if call.status == "intended" and not can_repeat:
                    self._unknown(call)
                if call.status == "unknown" and not (call.retry_authorized or can_repeat):
                    problem = UnknownOutcomeError(
                        "a previous request has no recorded outcome and may have been billed",
                        call_id=call.id,
                    )
                    break
                if call.request_hash != request_hash:
                    raise ValueError(
                        f"request differs from the journaled one for {key}; "
                        "the input_version must change with the input"
                    )
                if can_repeat and call.status != "succeeded":
                    if call.status == "intended":
                        call.status = "failed"
                        call.ended_at = datetime.now(UTC)
                        call.error = {
                            "message": "worker stopped before settlement",
                            "billing": "not_billed",
                        }
                        branch.reserved_usd -= call.reserved_usd
                    retry += 1
                    continue
                if call.status == "succeeded":
                    if call.response_hash is None:
                        raise CorruptArtifactError("the succeeded call has no response artifact")
                    return Begun(call.id, replay_hash=call.response_hash)
                error = call.error or {}
                if (
                    call.status == "failed"
                    and error.get("retryable") is True
                    and auto_retries is not None
                    and transient_retries < auto_retries(error.get("billing", "unknown"))
                ):
                    transient_retries += 1
                    retry += 1
                    continue
                # Explicit authorization starts a new allowance after an exhausted chain.
                if call.status in ("unknown", "failed") and call.retry_authorized:
                    transient_retries = 0
                    retry += 1
                    continue
                problem = ProviderError(
                    error.get("message", "the call failed"),
                    billing=error.get("billing", "unknown"),
                    retryable=error.get("retryable", False),
                )
                break
            if call is None:
                limits = Limits.model_validate(branch.limits)
                quote = self._quote(quote_usd)
                if repeatable and quote != 0:
                    raise ValueError("only free local calls may be repeatable")
                if branch.spent_usd + branch.reserved_usd + quote > limits.max_cost_usd:
                    raise LimitReachedError("max_cost_usd", "the cost limit would be exceeded")
                if kind == "llm" and branch.turns_used >= limits.max_turns:
                    raise LimitReachedError("max_turns", "the agent turn limit was reached")
                attempt = session.get_one(models.Attempt, attempt_id)
                checked_at = time.monotonic()
                elapsed_ms = max(0, (datetime.now(UTC) - attempt.started_at).total_seconds() * 1000)
                remaining_s = (limits.max_minutes * 60_000 - branch.working_ms - elapsed_ms) / 1000
                if remaining_s <= 0:
                    raise LimitReachedError("max_minutes", "the working time limit was reached")
                branch.reserved_usd += quote
                if kind == "llm":
                    branch.turns_used += 1
                row = models.Call(
                    attempt_id=attempt_id,
                    branch_id=branch_id,
                    call_key=key,
                    kind=kind,
                    provider=provider,
                    requested_model=model,
                    status="intended",
                    request_hash=request_hash,
                    reserved_usd=quote,
                )
                session.add(row)
                session.flush()
                return Begun(row.id, call_key=key, deadline_at=checked_at + remaining_s)
        # Raised outside the transaction so the move to "unknown" stays committed.
        raise problem

    def check_dispatch(self, branch_id: str) -> None:
        with self._sessions.begin() as session:
            lock_branch(session, branch_id)

    @staticmethod
    def _quote(source: Decimal | Callable[[], Decimal | None]) -> Decimal:
        try:
            quote = source() if callable(source) else source
        except PriceMissingError as error:
            raise LimitReachedError(
                "max_cost_usd", f"the cost limit cannot be enforced: {error.message}"
            ) from error
        if quote is None or not quote.is_finite() or quote < 0:
            raise LimitReachedError(
                "max_cost_usd", "the cost limit cannot be enforced without a finite quote"
            )
        return quote

    def finish(
        self,
        call_id: str,
        *,
        status: str,
        usage: list[UsageRecord],
        response_hash: str | None = None,
        served_model: str | None = None,
        provider_request_id: str | None = None,
        latency_ms: int | None = None,
        error: dict[str, Any] | None = None,
        billed: bool = True,
    ) -> None:
        with self._sessions.begin() as session:
            call = session.get_one(models.Call, call_id)
            branch = lock_branch(session, call.branch_id, allow_cancelled=True)
            session.refresh(call)
            if call.status != "intended":
                return
            call.status = status
            call.ended_at = datetime.now(UTC)
            call.response_hash = response_hash
            call.served_model = served_model
            if (
                call.provider == "anthropic"
                and served_model
                and served_model != call.requested_model
            ):
                branch.assistance = {**branch.assistance, "model_fallback": True}
            call.provider_request_id = provider_request_id
            call.latency_ms = latency_ms
            call.error = error
            for ordinal, record in enumerate(usage):
                session.add(
                    models.CallUsage(
                        call_id=call_id,
                        ordinal=ordinal,
                        cost_native=record.cost_native,
                        currency=record.currency,
                        cost_usd=record.cost_usd,
                        fx_rate=record.fx_rate,
                        price_version=record.price_version,
                        **record.line.model_dump(),
                    )
                )
            branch.reserved_usd -= call.reserved_usd
            if call.kind == "llm" and status == "failed" and not billed:
                # A request the provider refused is not one of the agent's turns.
                branch.turns_used -= 1
            known = [r.cost_usd for r in usage if r.cost_usd is not None]
            if usage and len(known) == len(usage):
                branch.spent_usd += sum(known, Decimal(0))
            elif billed:
                # Enforcement only: an unknown charge counts at the quoted maximum. The recorded
                # cost in call_usage stays unknown.
                branch.spent_usd += max(call.reserved_usd, sum(known, Decimal(0)))

    def mark_unknown(self, call_id: str) -> None:
        with self._sessions.begin() as session:
            call = session.get_one(models.Call, call_id)
            lock_branch(session, call.branch_id, allow_cancelled=True)
            session.refresh(call)
            if call.status == "intended":
                self._unknown(call)

    @staticmethod
    def _unknown(call: models.Call) -> None:
        call.status = "unknown"
        call.ended_at = datetime.now(UTC)
        call.latency_ms = int((call.ended_at - call.intent_at).total_seconds() * 1000)


def blocked_call(session: Session, branch_id: str) -> str | None:
    return session.scalar(
        select(models.Call.id)
        .where(
            models.Call.branch_id == branch_id,
            models.Call.status == "unknown",
            models.Call.retry_authorized.is_(False),
        )
        .order_by(models.Call.intent_at.desc())
        .limit(1)
    )


def authorize_failed(session: Session, branch_id: str) -> None:
    """Resuming a failed branch is the user asking to try again; completed calls still replay."""
    session.execute(
        update(models.Call)
        .where(models.Call.branch_id == branch_id, models.Call.status == "failed")
        .values(retry_authorized=True)
    )


def authorize_unknown(branch: models.Branch, call: models.Call) -> None:
    # The original charge is still possible. Authorization only releases the reservation
    # into the enforcement total; recorded usage stays unknown.
    branch.reserved_usd -= call.reserved_usd
    branch.spent_usd += call.reserved_usd
    call.retry_authorized = True
