"""Shared voice choices for configuration and worker dispatch."""

from dataclasses import dataclass

from agentflorence.core.run_config import VoiceSettings

PROSODY = ("style", "speed")
ELEVEN_COMMON = ("stability", "similarity_boost")


@dataclass(frozen=True)
class VoiceOption:
    models: dict[str, tuple[str, ...]]
    transcriber: str
    key: str | None = None

    @property
    def default_model(self) -> str:
        return next(iter(self.models))


VOICES = {
    "fake": VoiceOption({"fake": ()}, "fake"),
    "sarvam": VoiceOption(
        {"bulbul:v4-flash": ("pace",), "bulbul:v3": ("pace",)},
        "saaras:v4",
        "SARVAM_API_KEY",
    ),
    "elevenlabs": VoiceOption(
        {
            "eleven_v4": ELEVEN_COMMON,
            "eleven_multilingual_v2": (*ELEVEN_COMMON, *PROSODY),
            "eleven_flash_v2_5": (*ELEVEN_COMMON, *PROSODY),
        },
        "scribe_v3",
        "ELEVENLABS_API_KEY",
    ),
}
VOICE_RANGES = {
    "pace": (0.5, 2.0),
    "speed": (0.7, 1.2),
    **dict.fromkeys(
        ("stability", "similarity_boost", "style"),
        (0.0, 1.0),
    ),
}


def voice_model(voice: VoiceSettings) -> str:
    return voice.model or VOICES[voice.provider].default_model


def voice_problems(voice: VoiceSettings) -> list[str]:
    option = VOICES[voice.provider]
    model = voice_model(voice)
    if model not in option.models:
        return [f"{model} is not a supported {voice.provider} voice model"]
    if voice.provider == "fake":
        return []
    problems = []
    if not voice.voice_id.strip() or (
        voice.provider == "elevenlabs" and voice.voice_id == "default"
    ):
        problems.append(
            "ElevenLabs requires an account voice ID"
            if voice.provider == "elevenlabs"
            else "Sarvam requires a speaker ID or default"
        )
    settings = dict(voice.other)
    if "similarity" in settings and "similarity_boost" not in settings:
        settings["similarity_boost"] = settings.pop("similarity")
    for name in ("pace", "stability"):
        value = getattr(voice, name)
        if value is not None:
            settings[name] = value
    for name, value in settings.items():
        if name not in option.models[model]:
            problems.append(f"{model} does not support {name}")
        else:
            low, high = VOICE_RANGES[name]
            if (
                isinstance(value, bool)
                or not isinstance(value, int | float)
                or not low <= value <= high
            ):
                problems.append(f"{name} must be between {low:g} and {high:g}")
    return problems
