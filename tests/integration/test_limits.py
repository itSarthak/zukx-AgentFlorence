from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from agentflorence.core.errors import LimitReachedError
from agentflorence.core.money import Money
from agentflorence.storage import models
from agentflorence.storage.ledger import Ledger
from tests.support.harness import Harness
from tests.support.rows import make_attempt, make_branch

pytestmark = pytest.mark.integration


@pytest.fixture
def budget(sessions: sessionmaker[Session]) -> tuple[str, str]:
    branch_id = make_branch(sessions)
    with sessions.begin() as session:
        branch = session.get_one(models.Branch, branch_id)
        branch.limits = {"max_cost_usd": "1", "max_turns": 2, "max_minutes": 1}
    return branch_id, make_attempt(sessions, branch_id)


def admit(ledger: Ledger, budget: tuple[str, str], key: str, quote: str) -> str:
    return ledger.begin(
        branch_id=budget[0],
        attempt_id=budget[1],
        base_key=key,
        kind="llm",
        provider="fake",
        model="fake",
        request_hash="hash",
        quote_usd=Decimal(quote),
    ).call_id


def test_concurrent_admissions_cannot_share_a_budget(
    sessions: sessionmaker[Session], budget: tuple[str, str]
) -> None:
    def try_admit(key: str) -> str:
        try:
            admit(Ledger(sessions), budget, key, "0.60")
        except LimitReachedError as error:
            return error.limit
        return "admitted"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(try_admit, ["a", "b"])) == ["admitted", "max_cost_usd"]


def test_unknown_usage_settles_at_the_quote_for_enforcement(
    sessions: sessionmaker[Session], budget: tuple[str, str]
) -> None:
    ledger = Ledger(sessions)
    ledger.finish(admit(ledger, budget, "a", "0.60"), status="failed", usage=[])
    with pytest.raises(LimitReachedError, match="cost"):
        admit(ledger, budget, "b", "0.41")
    admit(ledger, budget, "b", "0.40")


@pytest.mark.parametrize(
    ("field", "value", "limit"),
    [("working_ms", 60_000, "max_minutes"), ("turns_used", 2, "max_turns")],
)
def test_limits_also_apply_to_shared_work(
    sessions: sessionmaker[Session],
    budget: tuple[str, str],
    field: str,
    value: int,
    limit: str,
) -> None:
    with sessions.begin() as session:
        branch = session.get_one(models.Branch, budget[0])
        branch.kind = "shared"
        setattr(branch, field, value)
    with pytest.raises(LimitReachedError) as stopped:
        admit(Ledger(sessions), budget, "a", "0.01")
    assert stopped.value.limit == limit


def test_current_attempt_counts_but_prior_pause_and_queue_time_do_not(
    sessions: sessionmaker[Session], budget: tuple[str, str]
) -> None:
    ledger = Ledger(sessions)
    old = datetime.now(UTC) - timedelta(days=1)
    with sessions.begin() as session:
        attempt = session.get_one(models.Attempt, budget[1])
        attempt.queued_at = old
        session.get_one(models.Branch, budget[0]).created_at = old
    admit(ledger, budget, "a", "0.01")
    with sessions.begin() as session:
        session.get_one(models.Attempt, budget[1]).started_at = old
    with pytest.raises(LimitReachedError, match="working time"):
        admit(ledger, budget, "b", "0.01")


@pytest.mark.parametrize("quote", ["NaN", "Infinity", "-1"])
def test_no_finite_nonnegative_quote_means_no_intent(
    sessions: sessionmaker[Session], budget: tuple[str, str], quote: str
) -> None:
    with pytest.raises(LimitReachedError, match="finite quote"):
        admit(Ledger(sessions), budget, "a", quote)
    with sessions() as session:
        assert session.scalar(select(models.Call.id)) is None


def test_missing_exchange_rate_does_not_admit_a_paid_call(
    app: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.services.paid.fx.clear()
    monkeypatch.setattr(app.llm, "quote", lambda _: Money(Decimal("1"), "INR"))
    run_id = app.start()
    app.drain()
    branch = app.branch(run_id)
    assert branch["status"] == "stopped_limit"
    assert "finite quote" in branch["stop_reason"]
    assert not app.llm.requests
