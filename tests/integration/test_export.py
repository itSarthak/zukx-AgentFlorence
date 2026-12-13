"""Exports carry the same figures as the API and no secret (FR-036, FR-042)."""

import csv
import io
import json

import pytest
from sqlalchemy import select

from agentflorence.storage import models
from tests.support.harness import ARTICLE, Harness

pytestmark = pytest.mark.integration


def history(app: Harness) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(app.client.export_history())))


def test_the_json_export_is_the_full_record(app: Harness) -> None:
    run = app.deliver()
    app.client.rate(app.branch(run)["id"], 5, "good")
    export = app.client.export_run(run)
    assert export["run"] == app.client.inspect(run)
    assert export["trace"] == app.client.trace(run)
    assert export["article"] == ARTICLE
    response = app.http.get(f"/api/runs/{run}/export.json")
    assert "attachment" in response.headers["content-disposition"]


def test_the_history_csv_matches_the_api(app: Harness) -> None:
    run = app.deliver()
    app.client.rate(app.branch(run)["id"], 3, "")
    [row] = app.client.runs()
    [line] = history(app)
    assert line["run_id"] == run and line["status"] == "delivered"
    for name in ("cost_usd", "input_tokens", "output_tokens", "total_tokens"):
        assert line[name] == str(row["totals"][name]["value"]), name
    assert line["cost_incomplete"] == "no"
    assert float(line["total_time_s"]) == round(row["total_time_ms"] / 1000, 1)
    assert float(line["active_time_s"]) == round(row["active_time_ms"] / 1000, 1)
    assert line["ratings"] == "fake-writer-good: 3"


def test_unknown_is_written_as_unknown(app: Harness) -> None:
    app.start()
    app.drain()
    with app.services.sessions.begin() as session:
        for usage in session.scalars(select(models.CallUsage)):
            usage.cost_usd = usage.input_tokens = usage.output_tokens = None
    [line] = history(app)
    assert line["cost_usd"] == "unknown" and line["total_tokens"] == "unknown"


@pytest.mark.parametrize("start", ["=", "+", "-", "@"])
def test_a_cell_cannot_become_a_spreadsheet_formula(app: Harness, start: str) -> None:
    title = f'{start}HYPERLINK("http://example.test")'
    app.start(title=title)
    [line] = history(app)
    assert line["article"] == "'" + title


def test_no_secret_reaches_an_export(app: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-ant-test-0123456789abcdefghij"
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)
    run = app.deliver(article=ARTICLE + f"\nA key pasted by mistake: {secret}\n")
    text = json.dumps(app.client.export_run(run)) + app.client.export_history()
    assert secret not in text
    assert "agentflorence:agentflorence@" not in text
