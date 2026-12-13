# Contract: model, voice, transcription and search adapters

Every adapter and every fake passes one shared contract suite per interface.

## LLM

```python
class LLMProvider(Protocol):
    def capabilities(self, model: str) -> Capabilities: ...
    def quote(self, request: GenerationRequest) -> Money: ...  # upper bound, before sending
    async def generate(self, request: GenerationRequest) -> GenerationResult: ...
```

`GenerationRequest`: `model`, `system`, `messages` (text, image, tool call, tool result,
continuation), `output_schema`, `tools`, `params`, `correlation_id`, `call_key`, `deadline`.

`GenerationResult`: `content`, `tool_calls`, `stop_reason` (`end`, `tool_use`, `max_tokens`,
`refusal`, `other`), `usage` (a list of lines, one per model billed), `provider_request_id`,
`latency_ms`, `served_model`, `continuation`.

Additions to the proposed interface, and why:

- `continuation`: an opaque, versioned block owned by the adapter (signed reasoning blocks, thought
  signatures, reasoning content, tool call ids). The loop stores it and passes it back unchanged to
  the same adapter and model. Without it, multi-turn tool use fails. It is hidden from traces.
- `quote` and `call_key`: needed for cost limits and no-repeat.
- `usage` as a list: a fallback can bill two models in one call.

### Rules

- SDK and transport retries are off. A retry is a new call with its own key.
- `ProviderError` states `billing`: `not_billed`, `billed` (with usage) or `unknown`. `not_billed` is
  used only where the provider documents it.
- History is append-only within one loop. The adapter never trims or edits earlier turns.
- Nothing is assumed about a compatible endpoint: capabilities come from `config/models.yaml`.
- Unsupported parameters are never sent; the panel disables them.

### Claude adapter

- Send `output_config.effort` explicitly; never send `temperature`, `top_p`, `top_k` or a thinking
  budget.
- Structured output through `output_config.format`. Tools use `strict: true` with
  `tool_choice: auto`; forced tool choice is rejected by current models.
- Stream and collect the final message. Validate tool inputs before running them.
- Check `stop_reason` before reading content; `refusal` is a recorded outcome.
- Server-side fallbacks: `fallbacks: "default"` with beta `server-side-fallback-2026-07-01`, on
  models that support it (not Haiku 5.5). Price each entry of `usage.iterations` at its own model,
  record `served_model`, and mark the branch when a fallback answered.
- Reasoning tokens come from `usage.output_tokens_details.thinking_tokens`.

Rules for the other providers are in [research.md](../research.md).

## Voice and transcription

```python
class TTSProvider(Protocol):
    def quote(self, request: SpeechRequest) -> Money: ...
    async def synthesize(self, request: SpeechRequest) -> SpeechAudio   # wav, characters, provider timings or none

class Transcriber(Protocol):
    def quote(self, audio_seconds: float) -> Money: ...
    async def transcribe(self, audio: bytes, language: str) -> Transcript   # words with start and end
```

The audio step returns `SpeechResult` (wav, word timings, characters billed, extra calls), the same
shape for both voices. Each request is journaled as its own call.

1. Synthesize.
2. Normalise loudness and silence with fixed ffmpeg settings. Keep the raw and processed bytes.
3. Check duration (20-30 s) before transcribing.
4. Transcribe the processed audio. This happens for both voices: provider timing from the input text
   cannot verify what was spoken.
5. Word timings: ElevenLabs from its timing endpoint mapped onto the processed audio; Sarvam from the
   transcript aligned to script words.
6. Compare transcript and script after normalising numbers ("fifty" equals "50"): at most 10% of
   words differ and every number matches.
7. Freeze on pass. On failure, reopen the approval pause with the reason. Nothing is regenerated
   without the user.

If processing changes silence or tempo, provider timings are invalid; the transcript timings are
then used and the run records it.

## Search

```python
class SearchProvider(Protocol):
    def quote(self, query: str) -> Money: ...
    async def search(self, query: str, limit: int) -> list[SearchHit]   # url, title, snippet
```

One implementation serves every run. The shared-step model turns hits into proposed additions; an
addition keeps the URL of the hit it came from, and one whose URL is not in the hits is discarded.
Page contents are untrusted and are not fetched in this version.
