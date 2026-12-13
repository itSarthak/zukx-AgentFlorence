# Research and Decisions

Read on 2026-12-13. Provider facts change; Phase 0 re-checks every pin and price it uses.

## 1. Versions

**Decision**: pin these. **Rationale**: current stable releases, checked directly against PyPI and
npm unless noted. **Alternative**: older, longer-proven releases, not chosen because nothing here
depends on old behaviour.

| Component | Pin | Note |
|---|---|---|
| Python | 3.12 (3.12.16) | Installed by uv in the images |
| uv | 0.13.15 | The local install is 0.10.7; upgrade in Phase 0 |
| ruff, mypy, pytest | 0.17.7, 2.4.1, 9.2.0 | |
| import-linter, pytest-socket | 2.17, 0.8.1 | Import rules; socket blocking |
| langgraph, checkpoint-postgres | 1.3.3, 3.3.0 | Call `.setup()`; own connections need `autocommit=True`, `row_factory=dict_row` |
| fastapi, pydantic, uvicorn | 0.168.0, 2.14.4, 0.56.0 | |
| sqlalchemy, alembic, psycopg | 2.1.10, 1.20.1, 3.3.10 | Use `postgresql+psycopg://` |
| anthropic, google-genai, openai | 2.20.0, 3.9.0, 3.68.0 | |
| elevenlabs, sarvamai | 2.82.0, 0.1.50 | |
| Postgres image | `postgres:17` by digest | 17.12, arm64 available |
| mlflow | 3.18.1 | Start with `--allowed-hosts "mlflow:5000,localhost:*"` and keep the check on |
| jupyterlab | 4.6.7 | |
| Node | 22 LTS (22.24.0) | |
| Renderer: react, framer-motion, vite, puppeteer | 18.3.1, 15.0.2, 8.4.2, 26.1.0 | React 18 is what the existing engine is proven with |
| UI: react, @mantine/core, lucide-react, vite | 19.3.1, 9.9.1, 1.91.0, 8.4.2 | Mantine 9 requires React 19.2 or later |
| TypeScript | 6.0.3 | 7.0.2 is current; tool support for 7 is unverified, so revisit in Phase 0 |

**Re-checked during setup**: every Python and npm pin above still matches its registry, so none
changed. Image digests are recorded in `docker-compose.yml`, `docker/` and `renderer/Dockerfile`. The
host uv was left at 0.10.7 (it reads the lock file); images use 0.13.15.

## 2. Search service

**Decision**: Tavily, basic search.
**Rationale**: results carry `url` and `content`; its guidance permits keeping URLs and snippets,
subject to publisher rights; US$0.008 per search with 1,000 free credits a month
([pricing](https://docs.tavily.com/documentation/api-credits),
[retention](https://help.tavily.com/articles/1612400809-storing-caching-retaining-output)).
**Alternatives**: Brave (US$0.005, but storing results needs a custom plan); Exa (cheaper tier, but
permission to store API results is unverified).
Key: `TAVILY_API_KEY`, worker only.

## 3. Model providers

**Decision**: one adapter per vendor behind the same contract, using vendor SDKs directly.
**Rationale**: continuation state, usage fields and prices differ; only `providers` imports SDKs.
**Alternative**: LangChain model wrappers, which hide the fields needed for accounting.

### Claude

From the Claude API reference (cached 2026-11-03). Adapter rules are in
[contracts/providers.md](contracts/providers.md).

| Model id | Input / output per 1M | Cache read |
|---|---|---|
| `claude-opus-5-5` | $4 / $20 | $0.20 |
| `claude-sonnet-5-5` | $2 / $10 | $0.10 |
| `claude-haiku-5-5` | $0.10 / $0.50 to 100k prompt tokens, $0.50 / $2.50 above | confirm in Phase 4 |

Cache writes cost about 1.25 times input. Default reviewer: `claude-sonnet-5-5`.

### Gemini ([pricing](https://aistudio.google.com/docs/pricing), checked)

| Model id | Input / output per 1M |
|---|---|
| `gemini-4-carbon`, `-neon`, `-hydrogen` | $4/$20, $3/$15, $1.50/$7.50 |
| `gemini-3.8-flash` | $0.75/$3.75; $1.50/$7.50 from 2027-01-01 |

From 2027-01-12, cache writes on Gemini 4 cost 1.25 times base input. Do not register
`gemini-4-argon`: from 2026-12-15 its requests go to Carbon.
`temperature` is ignored on 3.6 Flash and newer, so the control is disabled. Depth is
`thinking_level`. Signed thought parts must be replayed unchanged
([thinking](https://aistudio.google.com/docs/thinking)). Structured output accepts a subset of JSON
Schema.

### DeepSeek ([pricing](https://api-docs.deepseek.com/quick_start/pricing/), checked)

| Model id | Image input | Off-peak: cache hit / miss / output | Peak |
|---|---|---|---|
| `deepseek-flash` | Yes | $0.003 / $0.15 / $0.60 | double |
| `deepseek-v4-pro` | No | $0.022 / $0.66 / $1.98 | double |

Peak: 01:00-04:00 and 06:00-10:00 UTC, Monday to Friday, except Chinese public holidays, which the
price window must list.
JSON output is `json_object` only, so register `structured_output: false`. With tools, replay
`reasoning_content` on every later request or the call can fail
([thinking](https://api-docs.deepseek.com/guides/thinking_mode/)). Temperature is ignored while
thinking.

### OpenAI-compatible endpoints

Use the `openai` SDK with a configured base URL. Every capability and price is declared in
`config/models.yaml`; missing usage is recorded as unknown.

## 4. Voice and transcription

| Service | Models | Price | Timings |
|---|---|---|---|
| Sarvam speech ([pricing](https://docs.sarvam.ai/api/getting-started/pricing), checked) | `bulbul:v4-flash`, `bulbul:v3`; `speaker`, `pace` 0.5-2 | ₹2 and ₹3 per 1,000 characters | None |
| Sarvam transcription | `saaras:v4`, `timestamp_granularity: word` | ₹0.49 per minute; the price page does not name the model | Words |
| ElevenLabs speech ([endpoint](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps)) | `eleven_v4` and others; stability, similarity, style, speed | $0.08 per 1,000 characters; $0.04 for turbo and flash | Characters |
| ElevenLabs transcription | `scribe_v3` | $0.20 per audio hour | Words |

**Decision**: transcribe the processed audio for both voices, using the same vendor's transcriber.
**Rationale**: ElevenLabs timings describe the input text, so they cannot show what was said.
**Alternative**: one transcriber for both, which would require a second vendor's key for every run.

Existing limits to respect: Sarvam's synchronous transcription accepts up to 30 seconds, so duration
is checked first; the earlier pipeline spells numbers out in the script, so comparison normalises
number forms.

## 5. No repeated paid calls

**Decision**: a journal in Postgres with a fixed key per call, a reservation before sending, and a
block on unknown outcomes (see [plan.md](plan.md)).
**Rationale**: LangGraph re-runs a node on resume, so a checkpoint alone repeats calls.
**Alternatives**: checkpoint per call (still loses the gap between response and checkpoint);
provider idempotency keys (not offered consistently).

## 6. Graph and comparison modes

**Decision**: upstream and production parts of one graph; branches fork after frozen audio
(scene-writer) or after ingest (end-to-end); one job at a time.
**Rationale**: the same inputs are shared by construction, and timings are not distorted by branches
competing. **Alternative**: parallel branches, faster but with biased latency.

## 7. Renderer

**Decision**: reuse the existing engine (one seekable time value, PNG frames piped to ffmpeg,
explicit limited-range BT.709). Build with Vite programmatically, with no dev server. Let Puppeteer
download its Chrome during the image build; it supports Linux arm64
([requirements](https://pptr.dev/guides/system-requirements), checked).
**Alternatives**: a system Chromium package; emulated x86, which is slower.

**Decision**: restricted React plus measurement from outside the page
([contracts/renderer.md](contracts/renderer.md)).
**Rationale**: keeps agent-written scenes while stopping scene code from answering its own checks.
**Alternative**: a trusted scene tree with no model code at run time, rejected because it removes the
variety that choosing agent-written code was meant to give.

## 8. Local API protection

**Decision**: host list, origin check and a required custom header.
**Rationale**: a web page open in the same browser could otherwise start paid runs.
**Alternative**: session tokens, unnecessary for a single local user.

## 9. Trace viewer

**Decision**: export spans to MLflow from the Postgres journal after the fact.
**Rationale**: one source of truth; viewer failure cannot lose or change figures.
**Alternative**: automatic LangGraph tracing, which records a second, different account.

## To measure or confirm during implementation

| Item | Phase |
|---|---|
| Sarvam transcription price applies to `saaras:v4` | 5 |
| Transcription error rate on Indian English voices against the 10% limit | 5 |
| Scene quality from non-Claude writers | 6 |

## Measured in phase 4 (Linux arm64 container, 4 CPUs, 3 GB, mock narration)

- Scene gates over every frame: about 27 s. Export and video gate: about 59 s. Approval to delivered
  video: 88 s. Renderer memory peaked near 1.2 GiB (sampled with `docker stats`).
- Chrome's sandbox runs under `renderer/seccomp.json`: Docker's default profile (moby v28.3.0) plus
  `chroot`, `clone`, `setns` and `unshare`, with all capabilities dropped and no new privileges.
- Chrome for Testing has no Linux arm64 build, so the image uses Debian's `chromium`. It is not
  pinned to a version; its version string is part of the engine digest.

