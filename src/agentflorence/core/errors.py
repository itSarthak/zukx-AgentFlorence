"""Errors carry a stable code so both clients can act on them without parsing text."""

from typing import Any, Literal

from agentflorence.core.usage import UsageLine

Billing = Literal["not_billed", "billed", "unknown"]


class AgentFlorenceError(Exception):
    code = "error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(AgentFlorenceError):
    code = "not_found"


class ConflictError(AgentFlorenceError):
    code = "conflict"


class InvalidInputError(AgentFlorenceError):
    code = "invalid_input"


class CorruptArtifactError(AgentFlorenceError):
    code = "corrupt_artifact"


class PriceMissingError(AgentFlorenceError):
    """No price means the cost limit cannot be enforced, so the call is not sent."""

    code = "price_missing"


class UnknownOutcomeError(AgentFlorenceError):
    """A call may already have been billed. Only the user may authorise another (FR-040)."""

    code = "unknown_call_outcome"

    def __init__(self, message: str, call_id: str = "") -> None:
        super().__init__(message)
        self.call_id = call_id


class LimitReachedError(AgentFlorenceError):
    code = "limit_reached"

    def __init__(self, limit: str, message: str) -> None:
        super().__init__(message)
        self.limit = limit


class ProviderError(AgentFlorenceError):
    code = "provider_error"

    def __init__(
        self,
        message: str,
        *,
        billing: Billing,
        usage: list[tuple[UsageLine, str]] | None = None,
        retryable: bool = False,
        outcome_unknown: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.billing: Billing = billing
        self.usage = usage or []
        self.retryable = retryable
        self.outcome_unknown = outcome_unknown
        self.details = details or {}
