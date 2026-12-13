import json

import pytest
from sqlalchemy import select

from agentflorence.storage import models
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


def test_an_edited_plan_is_a_new_version_and_narration_is_frozen(app: Harness) -> None:
    run = app.start()
    app.drain()
    app.pick(run)
    plan = app.open_pause(run)["payload"]["plan"]
    plan["lines"][0]["text"] = "This opening line was rewritten by hand before approval."
    app.approve(run, plan=plan)

    branch = app.branch(run)
    with app.services.sessions() as session:
        versions = session.scalars(
            select(models.PlanVersion)
            .where(models.PlanVersion.branch_id == branch["id"])
            .order_by(models.PlanVersion.version)
        ).all()
        narration = session.scalars(select(models.Narration)).one()
    first, second = versions
    assert (first.author, second.author) == ("model", "user")
    assert second.parent_hash == first.artifact_hash != second.artifact_hash
    assert narration.status == "frozen" and narration.plan_version_id == second.id
    old = json.loads(app.services.artifacts.get(first.artifact_hash))
    assert old["lines"][0]["text"] != plan["lines"][0]["text"]
    words = json.loads(app.services.artifacts.get(narration.timings_hash))["words"]
    assert words[0]["text"] == "This"
    assert app.services.artifacts.get(narration.audio_hash)[:4] == b"RIFF"


def test_a_short_script_is_warned_about_at_approval(app: Harness) -> None:
    app.llm.script["Plan"] = lambda request: json.dumps(
        {
            "lines": [
                {
                    "text": "Too short.",
                    "diagram_change": "d",
                    "appears": "a",
                    "leaves": "l",
                    "carries_over": "c",
                    "colour_roles": {},
                    "readout": "r",
                }
            ]
        }
    )
    run = app.start()
    app.drain()
    app.pick(run)
    assert "65" in app.open_pause(run)["payload"]["warnings"][0]
