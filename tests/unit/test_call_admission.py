from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from agentflorence.core.errors import CorruptArtifactError, LimitReachedError
from agentflorence.storage import models
from agentflorence.storage.ledger import Ledger


def test_ledger_refuses_intent_when_quote_exceeds_remaining_cost() -> None:
    sessions = MagicMock()
    session = sessions.begin.return_value.__enter__.return_value
    session.get_one.return_value = models.Branch(
        limits={"max_cost_usd": "1"},
        spent_usd=Decimal("0.5"),
        reserved_usd=Decimal("0.4"),
        working_ms=0,
        turns_used=0,
    )
    session.scalar.return_value = None
    with pytest.raises(LimitReachedError, match="cost"):
        Ledger(sessions).begin(
            branch_id="branch",
            attempt_id="attempt",
            base_key="operation",
            kind="llm",
            provider="fake",
            model="fake",
            request_hash="hash",
            quote_usd=Decimal("0.11"),
        )
    session.add.assert_not_called()


def test_success_without_a_response_cannot_dispatch_again() -> None:
    sessions = MagicMock()
    session = sessions.begin.return_value.__enter__.return_value
    session.scalar.return_value = models.Call(
        status="succeeded", call_key="operation:r0", request_hash="hash"
    )
    with pytest.raises(CorruptArtifactError, match="response"):
        Ledger(sessions).begin(
            branch_id="branch",
            attempt_id="attempt",
            base_key="operation",
            kind="llm",
            provider="fake",
            model="fake",
            request_hash="hash",
            quote_usd=Decimal("0.01"),
        )
