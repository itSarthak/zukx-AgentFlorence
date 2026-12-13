from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from agentflorence.agents.scene_writer import parse_submission
from agentflorence.api import service
from agentflorence.api.deps import ApiDeps
from agentflorence.core.settings import Settings
from agentflorence.core.usage import UsageLine
from agentflorence.observability.cost import PriceList
from agentflorence.observability.paid_call import PaidCaller
from agentflorence.providers.registry import Registry


def test_closed_submit_scene_payload_preserves_renderer_maps() -> None:
    payload = {
        "files": [{"name": "Scene.jsx", "source": "export default Scene;"}],
        "cues": [{"name": "intro", "word": 0, "lead": 0.15}],
    }
    scene = parse_submission(payload)
    assert scene.files == {"Scene.jsx": "export default Scene;"}
    assert scene.cues == {"intro": {"word": 0, "lead": 0.15}}


def test_default_live_reviewer_and_registry_prices() -> None:
    registry = Registry.load(Path("config/models.yaml"))
    prices = PriceList.load(Path("config/prices.yaml"))
    assert registry.entry(registry.reviewer).capabilities.image_input
    for entry in registry.entries.values():
        assert prices.highest(entry.price_ref, datetime(2026, 12, 13, tzinfo=UTC))
    assert "temperature" not in registry.entry("deepseek-flash").capabilities.params


def test_mock_schema_names_the_fake_reviewer_and_real_voice_controls() -> None:
    deps = cast(
        ApiDeps,
        SimpleNamespace(
            settings=Settings(),
            registry=Registry.load(Path("config/models.yaml")),
            prices=PriceList.load(Path("config/prices.yaml")),
        ),
    )
    schema = service.config_schema(deps)
    assert schema["reviewer"] == "fake-reviewer"
    assert schema["voices"]["elevenlabs"]["controls"]["stability"]["supported"]
    assert not schema["voices"]["sarvam"]["controls"]["stability"]["supported"]


def test_explicitly_unbilled_claude_iteration_has_zero_cost() -> None:
    caller = cast(PaidCaller, SimpleNamespace())
    row = PaidCaller._record(
        caller,
        UsageLine(model="claude-opus-5", raw={"billing": "not_billed"}),
        "anthropic/claude-opus-5",
        datetime(2026, 12, 13, tzinfo=UTC),
    )
    assert row.cost_usd == Decimal(0)


def test_non_native_writer_executes_validated_json_actions() -> None:
    from agentflorence.agents.scene_writer import Checked, Scene, write_scene
    from agentflorence.providers.base import GenerationResult, Message, TextPart

    class Tools:
        def check(self, scene: Scene, turn: int) -> Checked:
            assert "Scene.jsx" in scene.files
            return Checked(True)

        def stills(self, scene: Scene, times: list[float], turn: int) -> list[bytes]:
            raise AssertionError("no stills requested")

        def record(self, call: object, result: object, turn: int, elapsed_ms: int) -> None:
            pass

    def turn(history: list[Message], index: int) -> GenerationResult:
        content = (
            '{"action":{"name":"submit_scene","input":{"files":[{"name":"Scene.jsx","source":"code"}],'
            '"cues":[]}}}'
        )
        return GenerationResult(
            content=content,
            served_model="text",
            stop_reason="end",
            usage=[],
            provider_request_id="test",
            latency_ms=1,
        )

    assert write_scene(
        turn,
        Tools(),
        Message(role="user", content=[TextPart(text="Write a scene")]),
        retries=0,
        max_turns=1,
        images=False,
        native_tools=False,
    ).files == {"Scene.jsx": "code"}


def test_live_audio_processing_discards_timing_anchors() -> None:
    import asyncio

    from agentflorence.audio.base import SpeechRequest
    from agentflorence.audio.fake import FakeTTS, embedded_words, wav_seconds
    from agentflorence.core.run_config import VoiceSettings
    from agentflorence.workflow.nodes.narration import prepare_audio

    request = SpeechRequest(text="Example spoken words.", correlation_id="test", call_key="test")
    speech = asyncio.run(FakeTTS().synthesize(request))
    processed = prepare_audio(VoiceSettings(provider="elevenlabs"), speech.wav)
    assert 20 < wav_seconds(processed.wav) < 30
    assert processed.wav != speech.wav and not embedded_words(processed.wav)
    assert processed.tempo_changed and processed.silence_changed


def test_duplicate_scene_files_are_rejected_before_the_renderer() -> None:
    with pytest.raises(ValueError, match="duplicate file"):
        parse_submission(
            {
                "files": [
                    {"name": "Scene.jsx", "source": "first"},
                    {"name": "Scene.jsx", "source": "second"},
                ],
                "cues": [],
            }
        )


def test_selected_compatible_model_does_not_require_unselected_endpoint_key() -> None:
    from agentflorence.providers.base import GenerationRequest
    from agentflorence.providers.registry import ModelEntry
    from agentflorence.workflow.services import model_providers

    settings = Settings(provider_mode="live")
    prices = PriceList.load(Path("config/prices.yaml"))
    registry = Registry.load(Path("config/models.yaml"))
    base = registry.entry("fake-writer-good")
    models = []
    for name in ("first", "second"):
        models.append(
            ModelEntry.model_validate(
                {
                    **base.model_dump(),
                    "id": name,
                    "provider": "openai_compat",
                    "api_key_env": f"{name.upper()}_API_KEY",
                    "endpoint": f"https://{name}.invalid/v1",
                }
            )
        )
    registry = Registry(models, "first", "test")
    providers = model_providers(settings, prices, registry, {"FIRST_API_KEY": "unit-test"})
    request = GenerationRequest(
        model="first",
        system="Hello",
        messages=[],
        correlation_id="test",
        call_key="test",
    )
    assert providers.for_model("first").quote(request).amount > 0


def test_live_preflight_refuses_stale_worker_readiness() -> None:
    from datetime import timedelta

    class Session:
        def get(self, *args: object) -> object:
            return SimpleNamespace(
                present={"ANTHROPIC_API_KEY": True},
                updated_at=datetime.now(UTC) - timedelta(hours=1),
            )

        def __enter__(self) -> "Session":
            return self

        def __exit__(self, *args: object) -> None:
            pass

    deps = cast(
        ApiDeps,
        SimpleNamespace(
            settings=Settings(provider_mode="live"),
            registry=Registry.load(Path("config/models.yaml")),
            prices=PriceList.load(Path("config/prices.yaml")),
            sessions=Session,
        ),
    )
    result = service.preflight(deps, {"models": ["claude-sonnet-5-5"]})
    assert not result["ready"]
    assert any("ANTHROPIC_API_KEY" in problem for problem in result["errors"])


def test_review_prompt_can_replay_the_version_recorded_before_upgrade() -> None:
    import hashlib

    from agentflorence.core.prompts import PromptLibrary

    path = Path("prompts/reviewer/v1.md")
    version = "reviewer@v1+" + hashlib.sha256(path.read_bytes()).hexdigest()[:8]
    library = PromptLibrary(path.parent.parent)
    assert library.load("reviewer").version != version
    assert library.load("reviewer", recorded_version=version).version == version


def test_text_writer_receives_fixed_review_of_a_failed_gate_frame() -> None:
    from agentflorence.agents.scene_writer import Checked, Scene, write_scene
    from agentflorence.providers.base import GenerationResult, Message, TextPart, ToolCall

    class Tools:
        def check(self, scene: Scene, turn: int) -> Checked:
            assert "Scene.jsx" in scene.files
            if turn == 0:
                return Checked(False, ["layout issue"], b"failing-frame")
            return Checked(True)

        def stills(self, scene: Scene, times: list[float], turn: int) -> list[bytes]:
            raise AssertionError("the failed gate has already captured a frame")

        def record(self, call: object, result: object, turn: int, elapsed_ms: int) -> None:
            pass

    def turn(history: list[Message], index: int) -> GenerationResult:
        if index:
            last = history[-1].content
            assert any(p.type == "tool_result" and "move the label up" in p.content for p in last)
            assert not any(p.type == "image" for p in last)
        calls = [
            ToolCall(
                id="submission",
                name="submit_scene",
                input={"files": [{"name": "Scene.jsx", "source": "code"}], "cues": []},
            ),
            ToolCall(id="checks", name="run_checks", input={}),
        ]
        return GenerationResult(
            tool_calls=calls,
            served_model="text",
            stop_reason="tool_use",
            usage=[],
            provider_request_id="test",
            latency_ms=1,
        )

    def diagnose(frames: list[tuple[float, bytes]], turn: int) -> str:
        assert frames[0][1] == b"failing-frame"
        return "move the label up"

    assert write_scene(
        turn,
        Tools(),
        Message(role="user", content=[TextPart(text="Write a scene")]),
        retries=1,
        max_turns=2,
        images=False,
        diagnose=diagnose,
    ).files == {"Scene.jsx": "code"}


def test_writer_sees_requested_still_even_when_checks_pass_in_the_same_turn() -> None:
    from agentflorence.agents.scene_writer import Checked, Scene, write_scene
    from agentflorence.providers.base import GenerationResult, Message, TextPart, ToolCall

    class Tools:
        def check(self, scene: Scene, turn: int) -> Checked:
            return Checked(True)

        def stills(self, scene: Scene, times: list[float], turn: int) -> list[bytes]:
            return [b"frame"]

        def record(self, call: object, result: object, turn: int, elapsed_ms: int) -> None:
            pass

    observed: list[str] = []

    def turn(history: list[Message], index: int) -> GenerationResult:
        calls = []
        if index == 0:
            calls = [
                ToolCall(
                    id="submission",
                    name="submit_scene",
                    input={"files": [{"name": "Scene.jsx", "source": "code"}], "cues": []},
                ),
                ToolCall(id="checks", name="run_checks", input={}),
                ToolCall(id="stills", name="render_stills", input={"times": [1]}),
            ]
        else:
            observed.extend(part.data for part in history[-1].content if part.type == "image")
        return GenerationResult(
            tool_calls=calls,
            served_model="vision",
            stop_reason="tool_use" if calls else "end",
            usage=[],
            provider_request_id="test",
            latency_ms=1,
        )

    write_scene(
        turn,
        Tools(),
        Message(role="user", content=[TextPart(text="Write a scene")]),
        retries=1,
        max_turns=2,
        images=True,
    )
    assert observed == ["ZnJhbWU="]


def test_a_cut_off_reply_leaves_no_unanswered_tool_call_in_history() -> None:
    from agentflorence.agents.scene_writer import Checked, Scene, SceneRejectedError, write_scene
    from agentflorence.providers.base import (
        Continuation,
        GenerationResult,
        Message,
        TextPart,
    )

    class Tools:
        def check(self, scene: Scene, turn: int) -> Checked:
            return Checked(True)

        def stills(self, scene: Scene, times: list[float], turn: int) -> list[bytes]:
            return []

        def record(self, call: object, result: object, turn: int, elapsed_ms: int) -> None:
            pass

    histories: list[list[Message]] = []

    def turn(history: list[Message], index: int) -> GenerationResult:
        histories.append(history)
        return GenerationResult(
            stop_reason="max_tokens",
            continuation=Continuation(adapter="anthropic", data=[{"type": "tool_use"}]),
            served_model="writer",
            usage=[],
            provider_request_id="test",
            latency_ms=1,
        )

    with pytest.raises(SceneRejectedError):
        write_scene(
            turn,
            Tools(),
            Message(role="user", content=[TextPart(text="Write a scene")]),
            retries=0,
            max_turns=2,
            images=False,
        )
    # Sending the truncated block back would be refused: its tool call never got a result.
    (said,) = histories[1][1].content
    assert said.type == "text"
    assert "cut off" in histories[1][2].content[0].model_dump()["text"]


def test_a_smoke_run_of_every_configured_model_stays_under_its_cap() -> None:
    from agentflorence.workflow.services import model_providers
    from tests.live.test_smoke import CAP_USD, text_probe

    settings = Settings(provider_mode="live")
    prices = PriceList.load(Path("config/prices.yaml"))
    registry = Registry.load(Path("config/models.yaml"))
    total = Decimal(0)
    for provider in ("anthropic", "gemini", "deepseek"):
        smoke, requests = text_probe(registry, provider, "")
        keys = {e.key_name or "": "quote-only" for e in smoke.entries.values()}
        providers = model_providers(settings, prices, smoke, keys)
        total += sum((providers.for_model(r.model).quote(r).amount for r in requests), Decimal(0))
    assert total < CAP_USD


@pytest.mark.parametrize(
    ("kind", "asked"),
    [("cut_off", 4), ("chatting", 4), ("same_request", 5), ("one_new_request", 8)],
)
def test_the_writer_stops_when_it_is_going_round_in_circles(kind: str, asked: int) -> None:
    from agentflorence.agents.scene_writer import Checked, Scene, SceneRejectedError, write_scene
    from agentflorence.providers.base import GenerationResult, Message, TextPart, ToolCall

    class Tools:
        def check(self, scene: Scene, turn: int) -> Checked:
            return Checked(True)

        def stills(self, scene: Scene, times: list[float], turn: int) -> list[bytes]:
            return []

        def record(self, call: object, result: object, turn: int, elapsed_ms: int) -> None:
            pass

    turns: list[int] = []

    def turn(history: list[Message], index: int) -> GenerationResult:
        turns.append(index)
        repeats = kind == "same_request" or (kind == "one_new_request" and index == 3)
        calls = [ToolCall(id=str(index), name="render_stills", input={"times": [1.0]})]
        return GenerationResult(
            stop_reason="max_tokens" if kind == "cut_off" else "end",
            tool_calls=calls if repeats else [],
            served_model="writer",
            usage=[],
            provider_request_id="test",
            latency_ms=1,
        )

    with pytest.raises(SceneRejectedError, match="no progress"):
        write_scene(
            turn,
            Tools(),
            Message(role="user", content=[TextPart(text="Write a scene")]),
            retries=3,
            max_turns=40,
            images=False,
        )
    # Every reply is paid for, so a few useless ones in a row end the attempt.
    assert len(turns) == asked
