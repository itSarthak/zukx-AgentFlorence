from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import ProviderError, UnknownOutcomeError
from agentflorence.core.money import Money
from agentflorence.core.usage import UsageLine
from agentflorence.observability.cost import PriceList
from agentflorence.observability.paid_call import CallContext, Outcome, PaidCall, PaidCaller
from agentflorence.storage import models
from agentflorence.storage.artifacts import FileArtifactStore
from tests.support.rows import make_attempt, make_branch

pytestmark = pytest.mark.integration

PRICES = """
version: t
prices:
  - ref: fake/llm
    currency: USD
    effective_from: 2020-01-01
    per_million: {input: 1, cache_read: 0.1, cache_write: 1, output: 5}
"""


@pytest.fixture
def caller(
    sessions: sessionmaker[Session], artifacts: FileArtifactStore, tmp_path: Path
) -> PaidCaller:
    path = tmp_path / "prices.yaml"
    path.write_text(PRICES, encoding="utf-8")
    return PaidCaller(sessions, artifacts, PriceList.load(path), fx={}, pause=lambda _: None)


@pytest.fixture
def context(sessions: sessionmaker[Session]) -> CallContext:
    branch = make_branch(sessions)
    return CallContext(
        branch_id=branch,
        attempt_id=make_attempt(sessions, branch),
        step="plan",
        input_version="v1",
    )


def spec(context: CallContext, request: bytes = b"req") -> PaidCall:
    return PaidCall(
        context=context,
        kind="llm",
        provider="fake",
        model="fake-model",
        request=request,
        quote=Money(Decimal("0.01")),
    )


def outcome() -> Outcome:
    line = UsageLine(
        model="fake-model",
        input_tokens=1000,
        cache_read_tokens=0,
        cache_write_tokens=0,
        output_tokens=100,
    )
    return Outcome(response=b"answer", usage=[(line, "fake/llm")])


def the_call(sessions: sessionmaker[Session]) -> models.Call:
    with sessions() as session:
        return session.scalars(select(models.Call)).one()


def test_intent_is_committed_before_the_provider_is_invoked(
    caller: PaidCaller, context: CallContext, sessions: sessionmaker[Session]
) -> None:
    seen: list[str] = []

    def invoke() -> Outcome:
        seen.append(the_call(sessions).status)  # a separate connection sees it
        return outcome()

    assert caller.call(spec(context), invoke) == b"answer"
    assert seen == ["intended"]
    row = the_call(sessions)
    assert row.status == "succeeded" and row.latency_ms is not None
    with sessions() as session:
        usage = session.scalars(select(models.CallUsage)).one()
        assert usage.cost_usd == Decimal("0.0015")
        assert usage.price_version and usage.price_version.startswith("t+")
        branch = session.get_one(models.Branch, context.branch_id)
        assert (branch.spent_usd, branch.reserved_usd) == (Decimal("0.0015"), Decimal(0))


def test_finished_key_is_replayed_without_invoking(
    caller: PaidCaller, context: CallContext
) -> None:
    caller.call(spec(context), outcome)

    def never() -> Outcome:
        raise AssertionError("the provider was called twice")

    assert caller.call(spec(context), never) == b"answer"


def test_a_changed_request_under_the_same_key_is_a_bug(
    caller: PaidCaller, context: CallContext
) -> None:
    caller.call(spec(context), outcome)
    with pytest.raises(ValueError, match="input_version"):
        caller.call(spec(context, b"different"), outcome)


def test_intended_row_found_on_start_becomes_unknown_and_is_not_resent(
    caller: PaidCaller, context: CallContext, sessions: sessionmaker[Session]
) -> None:
    class Killed(BaseException):
        pass

    def dies() -> Outcome:
        raise Killed

    with pytest.raises(Killed):
        caller.call(spec(context), dies)
    assert the_call(sessions).status == "intended"

    for _ in range(2):
        with pytest.raises(UnknownOutcomeError):
            caller.call(spec(context), outcome)
    assert the_call(sessions).status == "unknown"
    with sessions() as session:
        branch = session.get_one(models.Branch, context.branch_id)
        assert branch.reserved_usd == Decimal("0.01")  # kept until the user decides


def test_failed_calls_keep_their_usage_and_replay_the_failure(
    caller: PaidCaller, context: CallContext, sessions: sessionmaker[Session]
) -> None:
    line = UsageLine(
        model="fake-model",
        input_tokens=1000,
        cache_read_tokens=0,
        cache_write_tokens=0,
        output_tokens=0,
    )

    def refused() -> Outcome:
        raise ProviderError("overloaded", billing="billed", usage=[(line, "fake/llm")])

    with pytest.raises(ProviderError):
        caller.call(spec(context), refused)
    with pytest.raises(ProviderError) as replay:
        caller.call(spec(context), outcome)
    assert replay.value.billing == "billed"
    with sessions() as session:
        assert session.scalars(select(models.CallUsage)).one().cost_usd == Decimal("0.001")
        assert session.scalars(select(models.Call)).one().status == "failed"


def test_an_unexpected_exception_leaves_the_outcome_unknown(
    caller: PaidCaller, context: CallContext, sessions: sessionmaker[Session]
) -> None:
    def times_out() -> Outcome:
        raise TimeoutError

    with pytest.raises(UnknownOutcomeError):
        caller.call(spec(context), times_out)
    assert the_call(sessions).status == "unknown"


def test_an_authorised_retry_is_a_new_row_with_a_new_key(
    caller: PaidCaller, context: CallContext, sessions: sessionmaker[Session]
) -> None:
    def times_out() -> Outcome:
        raise TimeoutError

    with pytest.raises(UnknownOutcomeError):
        caller.call(spec(context), times_out)
    with sessions.begin() as session:
        session.scalars(select(models.Call)).one().retry_authorized = True
    assert caller.call(spec(context), outcome) == b"answer"
    with sessions() as session:
        calls = session.scalars(select(models.Call).order_by(models.Call.intent_at)).all()
    assert [c.status for c in calls] == ["unknown", "succeeded"]
    assert calls[0].call_key != calls[1].call_key
    assert datetime.now(UTC) >= calls[1].intent_at


def test_known_rate_limit_retries_once_and_replays_the_settled_success(
    caller: PaidCaller, context: CallContext
) -> None:
    from agentflorence.observability.paid_call import current_dispatch

    keys: list[str] = []

    def invoke() -> Outcome:
        keys.append(current_dispatch().call_key)
        if len(keys) == 1:
            raise ProviderError("rate limit", billing="not_billed", retryable=True)
        return outcome()

    assert caller.call(spec(context), invoke) == b"answer"
    assert caller.call(spec(context), invoke) == b"answer"
    assert keys == [f"{context.key()}:r0", f"{context.key()}:r1"]


@pytest.mark.parametrize(
    ("retryable", "unknown", "expected_dispatches"),
    [(False, False, 1), (True, False, 3), (True, True, 1)],
)
def test_retry_limit_and_known_outcome_are_preserved_after_restart(
    caller: PaidCaller,
    context: CallContext,
    retryable: bool,
    unknown: bool,
    expected_dispatches: int,
) -> None:
    from agentflorence.observability.paid_call import current_dispatch

    keys: list[str] = []

    def invoke() -> Outcome:
        keys.append(current_dispatch().call_key)
        raise ProviderError(
            "provider error",
            billing="unknown",
            retryable=retryable,
            outcome_unknown=unknown,
        )

    error = UnknownOutcomeError if unknown else ProviderError
    with pytest.raises(error):
        caller.call(spec(context), invoke)
    with pytest.raises(error):
        caller.call(spec(context), invoke)
    assert keys == [f"{context.key()}:r{i}" for i in range(expected_dispatches)]


def test_each_retry_of_a_rate_limit_waits_longer(caller: PaidCaller, context: CallContext) -> None:
    waits: list[float] = []
    caller.pause = waits.append

    def invoke() -> Outcome:
        raise ProviderError("rate limit", billing="unknown", retryable=True)

    with pytest.raises(ProviderError):
        caller.call(spec(context), invoke)
    # Asking again at once would only meet the same limit.
    assert waits == [2.0, 4.0]


def test_unbilled_rejections_are_waited_out_and_cost_nothing(
    caller: PaidCaller, context: CallContext, sessions: sessionmaker[Session]
) -> None:
    waits: list[float] = []
    caller.pause = waits.append

    def invoke() -> Outcome:
        if len(waits) < 4:
            raise ProviderError("overloaded", billing="not_billed", retryable=True)
        return outcome()

    assert caller.call(spec(context), invoke) == b"answer"
    # Long enough to outlast an overload or a per-minute limit.
    assert waits == [5.0, 10.0, 20.0, 40.0]
    with sessions() as session:
        branch = session.get_one(models.Branch, context.branch_id)
        # A refused request is not one of the agent's turns, and holds none of its budget.
        assert branch.turns_used == 1
        assert branch.reserved_usd == 0


def test_an_overload_that_never_clears_still_ends(
    caller: PaidCaller, context: CallContext, sessions: sessionmaker[Session]
) -> None:
    waits: list[float] = []
    caller.pause = waits.append

    def invoke() -> Outcome:
        raise ProviderError("overloaded", billing="not_billed", retryable=True)

    with pytest.raises(ProviderError):
        caller.call(spec(context), invoke)
    with pytest.raises(ProviderError):
        caller.call(spec(context), invoke)
    assert waits == [5.0, 10.0, 20.0, 40.0, 60.0]
    with sessions() as session:
        branch = session.get_one(models.Branch, context.branch_id)
        assert branch.turns_used == 0
        assert branch.spent_usd == 0 and branch.reserved_usd == 0
