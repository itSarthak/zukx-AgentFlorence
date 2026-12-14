"""Structured JSON logs with redaction applied to the whole record (FR-042, FR-043)."""

import json
import logging
import re
import sys
import traceback
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, TextIO

REDACTED = "[redacted]"
_SECRET_NAMES = re.compile(
    r"(api[-_]?key|authorization|password|secret|cookie|(^|[-_])token$|subscription)", re.IGNORECASE
)
_SECRET_SHAPES = [
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"tvly-[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
]
_known_secrets: set[str] = set()


def register_secrets(values: Iterable[str]) -> None:
    _known_secrets.update(v for v in values if len(v) >= 6)


def secret_name(name: str) -> bool:
    """Whether a field is named like one that holds a credential."""
    return _SECRET_NAMES.search(name) is not None


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: REDACTED if secret_name(str(k)) and v else redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        for secret in _known_secrets:
            value = value.replace(secret, REDACTED)
        for shape in _SECRET_SHAPES:
            value = shape.sub(REDACTED, value)
        return value
    if value is None or isinstance(value, bool | int | float):
        return value
    return redact(str(value))


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        return json.dumps(redact(data), default=str)


class Logger:
    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(f"agentflorence.{name}")

    def _log(self, level: int, message: str, fields: dict[str, Any]) -> None:
        error = fields.get("error")
        if isinstance(error, BaseException):
            fields = {
                **fields,
                "error": f"{type(error).__name__}: {error}",
                "traceback": "".join(traceback.format_exception(error)),
            }
        self._logger.log(level, message, extra={"fields": fields})

    def info(self, message: str, **fields: Any) -> None:
        self._log(logging.INFO, message, fields)

    def warning(self, message: str, **fields: Any) -> None:
        self._log(logging.WARNING, message, fields)

    def error(self, message: str, **fields: Any) -> None:
        self._log(logging.ERROR, message, fields)


def get_logger(name: str) -> Logger:
    return Logger(name)


def configure_logging(stream: TextIO | None = None, secrets: Iterable[str] = ()) -> None:
    register_secrets(secrets)
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(_JsonFormatter())
    root = logging.getLogger("agentflorence")
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    root.propagate = False
