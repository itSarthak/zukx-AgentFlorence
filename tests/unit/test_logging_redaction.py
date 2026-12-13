import io
import json

from agentflorence.observability.logging import configure_logging, get_logger, redact

KEY = "sk-ant-marker-1234567890abcdef"


def test_error_log_has_operation_and_correlation_id_without_secrets() -> None:
    stream = io.StringIO()
    configure_logging(stream=stream, secrets=[KEY, "hunter2-password"])
    try:
        raise RuntimeError(f"request with key {KEY} failed, Authorization: Bearer abc.def.ghi")
    except RuntimeError as error:
        get_logger("t").error(
            "provider call failed",
            operation="planner.generate",
            correlation_id="c-1",
            error=error,
            request={"headers": {"x-api-key": "zzz", "nested": ["hunter2-password"]}},
            api_key="plain",
            max_tokens=50,
        )
    text = stream.getvalue()
    record = json.loads(text.splitlines()[-1])
    assert record["operation"] == "planner.generate"
    assert record["correlation_id"] == "c-1"
    assert record["max_tokens"] == 50
    for secret in (KEY, "hunter2-password", "abc.def.ghi", '"zzz"', '"plain"'):
        assert secret not in text


def test_redact_handles_unregistered_keys_by_shape() -> None:
    assert "AIzaSyD-1234567890abcdefghijklmnop" not in str(
        redact("key=AIzaSyD-1234567890abcdefghijklmnop")
    )
