"""Validated output, with one repair call for models that cannot guarantee a schema."""

import json
import re
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from agentflorence.core.errors import AgentFlorenceError


class InvalidModelOutputError(AgentFlorenceError):
    code = "invalid_model_output"


class Ask(Protocol):
    def __call__(self, system: str, user: str, schema: dict[str, Any] | None) -> str: ...


Parse = Callable[[str], Any]


def schema_for[T: BaseModel](kind: type[T]) -> dict[str, Any]:
    return {**kind.model_json_schema(), "title": kind.__name__}


def _parse[T: BaseModel](kind: type[T], content: str) -> T:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
    return kind.model_validate(json.loads(text))


def structured[T: BaseModel](ask: Ask, system: str, user: str, kind: type[T]) -> T:
    schema = schema_for(kind)
    content = ask(system, user, schema)
    try:
        return _parse(kind, content)
    except (ValueError, ValidationError) as error:
        repair = f"{user}\n\nThe previous reply did not match the schema ({str(error)[:500]})."
        content = ask(system, f"{repair} Reply with valid JSON only.", schema)
    try:
        return _parse(kind, content)
    except (ValueError, ValidationError) as error:
        raise InvalidModelOutputError(
            f"the model did not return a valid {kind.__name__} after one repair"
        ) from error
