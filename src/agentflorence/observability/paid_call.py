"""The only way a model, voice, search or render call is made: journal, send once, record."""

import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import (
    LimitReachedError,
    PriceMissingError,
    ProviderError,
    UnknownOutcomeError,
)
from agentflorence.core.money import Money
from agentflorence.core.ports import ArtifactStore
from agentflorence.core.usage import UsageLine
from agentflorence.observability.cost import PriceList
from agentflorence.observability.logging import get_logger, redact
from agentflorence.storage.ledger import Begun, Ledger, UsageRecord
from agentflorence.storage.queue import CancelledError, LeaseLostError

log = get_logger("paid_call")
MAX_TRANSIENT_RETRIES = 2
# A retry that cannot be billed may wait out an overload: about two minutes in all.
MAX_UNBILLED_RETRIES = 5


def _retry_allowance(billing: str) -> int:
    return MAX_UNBILLED_RETRIES if billing == "not_billed" else MAX_TRANSIENT_RETRIES


def _retry_wait(billing: str, failures: int) -> float:
    if billing == "not_billed":
        return float(min(5 * 2 ** (failures - 1), 60))
    return 2.0**failures


@dataclass(frozen=True)
class CallContext:
    """Everything that makes a call unique, fixed before the request is sent."""

    branch_id: str
    attempt_id: str
    step: str
    input_version: str
    logical_attempt: int = 1
    turn: int = 0
    operation: int = 0
    correlation_id: str = ""

    def key(self) -> str:
        parts = (
            self.branch_id,
            self.step,
            self.input_version,
            self.logical_attempt,
            self.turn,
            self.operation,
        )
        return ":".join(str(p) for p in parts)


@dataclass(frozen=True)
class PaidCall:
    context: CallContext
    kind: str
    provider: str
    model: str
    request: bytes
    quote: Money | Callable[[], Money]
    # Free local work (rendering) may simply be done again after a failure or a crash.
    repeatable: bool = False


@dataclass
class Outcome:
    response: bytes
    # (what was used, price reference). A reference of None means the work is local and free.
    usage: list[tuple[UsageLine, str | None]] = field(default_factory=list)
    served_model: str | None = None
    provider_request_id: str | None = None
    latency_ms: int | None = None
    media_type: str = "application/json"


@dataclass(frozen=True)
class Dispatch:
    call_key: str
    deadline_at: float

    def remaining_s(self) -> float:
        return max(0, self.deadline_at - time.monotonic())


_active_dispatch: ContextVar[Dispatch | None] = ContextVar("active_dispatch", default=None)


def current_dispatch() -> Dispatch:
    dispatch = _active_dispatch.get()
    if dispatch is None:
        raise RuntimeError("no journaled dispatch is active")
    return dispatch


def bound_timeout(seconds: float) -> float:
    dispatch = _active_dispatch.get()
    return min(seconds, dispatch.remaining_s()) if dispatch is not None else seconds


class PaidCaller:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        artifacts: ArtifactStore,
        prices: PriceList,
        fx: dict[str, Decimal],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        pause: Callable[[float], None] = time.sleep,
    ) -> None:
        self.ledger = Ledger(sessions)
        self.artifacts = artifacts
        self.prices = prices
        self.fx = fx
        self.clock = clock
        self.pause = pause

    def call(self, spec: PaidCall, invoke: Callable[[], Outcome]) -> bytes:
        # Stored before anything is sent, so the trace can show what was asked even if it fails.
        request_hash = self.artifacts.put(spec.request, "text/plain; charset=utf-8")
        failures = 0
        while True:
            begun = self.ledger.begin(
                branch_id=spec.context.branch_id,
                attempt_id=spec.context.attempt_id,
                base_key=spec.context.key(),
                kind=spec.kind,
                provider=spec.provider,
                model=spec.model,
                request_hash=request_hash,
                quote_usd=lambda: self._quote_usd(spec),
                repeatable=spec.repeatable,
                auto_retries=None if spec.repeatable else _retry_allowance,
            )
            if begun.replay_hash is not None:
                return self.artifacts.get(begun.replay_hash)

            try:
                return self._dispatch(spec, invoke, begun)
            except ProviderError as error:
                failures += 1
                if (
                    spec.repeatable
                    or not error.retryable
                    or error.outcome_unknown
                    or failures > _retry_allowance(error.billing)
                ):
                    raise
                # Asking again at once would only meet the same limit.
                self.pause(_retry_wait(error.billing, failures))
                # The next admission counts the settled failures in the journal. A restarted
                # worker therefore has the same retry allowance and can replay a later success.

    def _dispatch(self, spec: PaidCall, invoke: Callable[[], Outcome], begun: Begun) -> bytes:
        self.ledger.check_dispatch(spec.context.branch_id)
        sent_at = self.clock()
        started = time.monotonic()
        dispatch = Dispatch(begun.call_key, begun.deadline_at)
        if not dispatch.remaining_s():
            self.ledger.finish(
                begun.call_id,
                status="failed",
                usage=[],
                billed=False,
                latency_ms=0,
                error={
                    "message": "the working time limit expired before dispatch",
                    "billing": "not_billed",
                },
            )
            raise LimitReachedError("max_minutes", "the working time limit was reached")
        token = _active_dispatch.set(dispatch)
        try:
            outcome = invoke()
        except (CancelledError, LeaseLostError):
            raise
        except ProviderError as error:
            self._failed(begun.call_id, error, sent_at, started)
            if error.outcome_unknown:
                raise UnknownOutcomeError(
                    self._unknown_reason(dispatch, redact(error.message)),
                    call_id=begun.call_id,
                ) from error
            if not dispatch.remaining_s():
                raise LimitReachedError(
                    "max_minutes", "the working time limit was reached during the call"
                ) from error
            raise
        except Exception as error:
            if spec.repeatable:
                self.ledger.finish(
                    begun.call_id,
                    status="failed",
                    usage=[],
                    latency_ms=int((time.monotonic() - started) * 1000),
                    error={"message": redact(str(error)), "billing": "not_billed"},
                    billed=False,
                )
                if not dispatch.remaining_s():
                    raise LimitReachedError(
                        "max_minutes", "the working time limit was reached during the call"
                    ) from error
                raise
            # The request may have reached the provider, so it is not safe to send it again.
            self.ledger.mark_unknown(begun.call_id)
            log.error(
                "call ended without an outcome",
                operation=f"{spec.context.step}.{spec.kind}",
                correlation_id=spec.context.correlation_id,
                error=error,
            )
            raise UnknownOutcomeError(
                self._unknown_reason(
                    dispatch, f"the call ended without an outcome ({type(error).__name__})"
                ),
                call_id=begun.call_id,
            ) from error
        finally:
            _active_dispatch.reset(token)

        response_hash = self.artifacts.put(outcome.response, outcome.media_type)
        self.ledger.finish(
            begun.call_id,
            status="succeeded",
            usage=[self._record(line, ref, sent_at) for line, ref in outcome.usage],
            response_hash=response_hash,
            served_model=outcome.served_model,
            provider_request_id=outcome.provider_request_id,
            latency_ms=outcome.latency_ms or int((time.monotonic() - started) * 1000),
        )
        if not dispatch.remaining_s():
            raise LimitReachedError(
                "max_minutes", "the working time limit was reached during the call"
            )
        return outcome.response

    @staticmethod
    def _unknown_reason(dispatch: Dispatch, message: str) -> str:
        if not dispatch.remaining_s():
            return f"the working time limit was reached and {message}"
        return message

    def _quote_usd(self, spec: PaidCall) -> Decimal | None:
        quote = spec.quote() if callable(spec.quote) else spec.quote
        rate = Decimal(1) if quote.currency == "USD" else self.fx.get(quote.currency)
        if rate is None or not rate.is_finite() or rate <= 0 or not quote.amount.is_finite():
            return None
        return quote.amount / rate

    def _failed(
        self, call_id: str, error: ProviderError, sent_at: datetime, started: float
    ) -> None:
        if error.outcome_unknown:
            self.ledger.mark_unknown(call_id)
            return
        self.ledger.finish(
            call_id,
            status="failed",
            usage=[self._record(line, ref, sent_at) for line, ref in error.usage],
            latency_ms=int((time.monotonic() - started) * 1000),
            error={
                "message": redact(error.message),
                "billing": error.billing,
                "retryable": error.retryable,
            },
            billed=error.billing != "not_billed",
        )

    def _record(self, line: UsageLine, ref: str | None, at: datetime) -> UsageRecord:
        if ref is None or line.raw.get("billing") == "not_billed":
            return UsageRecord(line, Decimal(0), "USD", Decimal(0), None, None)
        try:
            cost = self.prices.cost(ref, line, at, self.fx)
        except PriceMissingError:
            # Settlement must preserve a known outcome even if its usage cannot be priced.
            return UsageRecord(line, None, None, None, None, None)
        return UsageRecord(
            line,
            cost.cost_native,
            cost.currency,
            cost.cost_usd,
            cost.fx_rate,
            cost.price_version,
        )
