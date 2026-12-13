"""The call journal: intent is committed before a request leaves, outcome after (FR-039, FR-040)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import ProviderError, UnknownOutcomeError
from agentflorence.core.usage import UsageLine
from agentflorence.storage import models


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
        quote_usd: Decimal,
        repeatable: bool = False,
    ) -> Begun:
        """Return the stored result of a finished call, or commit the intent to make one."""
        problem: Exception
        with self._sessions.begin() as session:
            # The branch row serialises admissions, so two calls cannot claim one budget.
            branch = session.get_one(models.Branch, branch_id, with_for_update=True)
            retry = 0
            while True:
                key = f"{base_key}:r{retry}"
                call = session.scalar(select(models.Call).where(models.Call.call_key == key))
                if call is None:
                    break
                if repeatable and call.status != "succeeded":
                    if call.status == "intended":
                        call.status = "failed"
                        branch.reserved_usd -= call.reserved_usd
                    retry += 1
                    continue
                if call.status in ("intended", "unknown"):
                    call.status = "unknown"
                elif call.request_hash != request_hash:
                    raise ValueError(
                        f"request differs from the journaled one for {key}; "
                        "the input_version must change with the input"
                    )
                if call.status == "succeeded":
                    return Begun(call.id, replay_hash=call.response_hash)
                if call.retry_authorized:
                    retry += 1
                    continue
                if call.status == "unknown":
                    problem = UnknownOutcomeError(
                        "a previous request has no recorded outcome and may have been billed",
                        call_id=call.id,
                    )
                else:
                    error = call.error or {}
                    problem = ProviderError(
                        error.get("message", "the call failed"),
                        billing=error.get("billing", "unknown"),
                        retryable=error.get("retryable", False),
                    )
                break
            if call is None:
                branch.reserved_usd += quote_usd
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
                    reserved_usd=quote_usd,
                )
                session.add(row)
                session.flush()
                return Begun(row.id)
        # Raised outside the transaction so the move to "unknown" stays committed.
        raise problem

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
            branch = session.get_one(models.Branch, call.branch_id, with_for_update=True)
            call.status = status
            call.ended_at = datetime.now(UTC)
            call.response_hash = response_hash
            call.served_model = served_model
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
            known = [r.cost_usd for r in usage if r.cost_usd is not None]
            if usage and len(known) == len(usage):
                branch.spent_usd += sum(known, Decimal(0))
            elif billed:
                # Enforcement only: an unknown charge counts at the quoted maximum. The recorded
                # cost in call_usage stays unknown.
                branch.spent_usd += call.reserved_usd

    def mark_unknown(self, call_id: str) -> None:
        with self._sessions.begin() as session:
            session.get_one(models.Call, call_id).status = "unknown"
