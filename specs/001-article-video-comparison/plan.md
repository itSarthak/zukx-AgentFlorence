# Implementation Plan: AgentFlorence Article-to-Video Comparison Tool

**Branch**: `001-article-video-comparison` | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-article-video-comparison/spec.md`

## Summary

A local tool that turns an article into a 20-30 second narrated vertical video and compares models
and voices on quality, cost, tokens and time. A Python LangGraph workflow pauses for the user, an
agent writes React scene code, and an isolated Node renderer gates and renders it. Postgres records
every call so results are accountable and restarts do not pay twice. Web UI and notebook share one
API. The plan keeps the requested stack, services, tree and nine phases; the changes needed to meet
the constitution and spec are listed under "Changes to the request".

Related: [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/),
[quickstart.md](quickstart.md).

## Technical Context

**Language/Version**: Python 3.12; Node 22; TypeScript (UI). Exact pins in [research.md](research.md).

**Primary Dependencies**: LangGraph 1.3 with Postgres checkpointer, FastAPI, Pydantic 2,
SQLAlchemy 2, Alembic; React, Vite, Mantine, lucide-react; React, framer-motion, Vite, Puppeteer,
Chromium, ffmpeg in the renderer; Tavily for research search.

**Storage**: Postgres 17 (records, queue, checkpoints); content-addressed media on a Docker volume;
MLflow 3.18 on SQLite as a viewer only.

**Testing**: pytest with sockets blocked and recorded fixtures; Node test runner for the renderer;
Vitest for the UI.

**Target Platform**: Docker Compose on one machine. The development machine is Apple Silicon; the
Docker VM has 10 CPUs and 8.2 GB, so containers are Linux arm64.

**Project Type**: Local web application with a worker, a sandboxed renderer and a notebook client.

**Performance Goals**: Controls respond within 1 s; status within 5 s; first mock video within 30
minutes of starting setup. Render time on Linux is unmeasured until Phase 2.

**Constraints**: Ports on 127.0.0.1 only; keys only in the worker; renderer has no egress; one render
at a time; renderer memory limit sized for the 8.2 GB VM.

**Scale/Scope**: One user; hundreds of runs; 2-4 way comparisons.

## Constitution Check

Checked before research and again after design.

| Principle | How the plan meets it | Before | After |
|---|---|---|---|
| I. Test-driven development | Each phase lists failing tests first; sockets blocked; fakes and fixtures; one contract suite per adapter interface; pass and fail fixture per gate; live checks opt-in with a stated cost | Pass | Pass |
| II. Modularity and quality | Fixed packages; import-linter contracts; type and lint checks in pre-commit; thin notebook; every phase delivers through web UI and notebook | Fail as requested (UI only in Phase 7) | Pass after change 1 |
| III. Reproducibility and fairness | Hashed artifacts; frozen plan and audio; provenance on each run; serial, order-balanced branches; assistance and sample size shown | Pass | Pass |
| IV. Observability | Every call journaled in Postgres; unknown stays null; MLflow exported from the ledger | Pass | Pass |
| V. Security | Hardened renderer; scene allow-list; keys in worker env only; redacted structured logs; local API guard | Pass | Pass |
| VI. Spend control | Reservation before each call; cost, turn and time limits; intent before send | Pass | Pass, see interpretation |
| VII. Git hygiene | Conventional Commits per verified phase; `commit-msg` hook; delegate names kept out of tracked files | Pass | Pass |
| VIII. Documentation | README grows each phase and is checked on a clean clone | Pass | Pass |

**Interpretation to confirm (VI)**: "maximum wall time" is applied to working time. Time paused for
the user or waiting in the queue does not count; otherwise a paused run would expire.

## Changes to the request

| # | Change | Reason |
|---|---|---|
| 1 | Each phase adds its commands to the API, client, notebook and a basic web control. Phase 7 completes the UI | Constitution II |
| 2 | Phase 1 includes both pauses, the call ledger and ratings | Its exit (story 1 with metrics) needs them |
| 3 | Optional research is added to Phase 4 | No phase covered spec story 7 |
| 4 | History and trace move to Phase 3; export and MLflow stay in Phase 8 | Story 3 precedes comparison |
| 5 | Transcription also runs for ElevenLabs | Its timings echo the input text and cannot verify speech |
| 6 | A narration gate failure returns to the approval pause, not to the scene writer | Audio is frozen only after it passes; the writer cannot change it |
| 7 | `branch` gains a `shared` kind; new tables and columns | See [data-model.md](data-model.md) |
| 8 | Provider interface gains `quote`, `call_key`, `continuation`, a list of usage lines | See [contracts/providers.md](contracts/providers.md) |
| 9 | Scene code is restricted React; cues are data | Keeps gates trustworthy; the old cue gate parsed JavaScript by pattern |
| 10 | Python client path is `src/agentflorence/api/client.py` | The request named two paths |

**Rejected**: compiling a restricted JSX subset into a trusted scene tree, so that no model-written
code runs in the measured page. It is stronger against faked gate results, but it limits the agent to
fixed components, which reverses the decision to have the agent write scene code. The residual risk
is stated in [contracts/renderer.md](contracts/renderer.md).

## Project Structure

### Documentation (this feature)

```text
specs/001-article-video-comparison/
├── spec.md  plan.md  research.md  data-model.md  quickstart.md
├── contracts/   api.md  providers.md  renderer.md  config-files.md
├── checklists/  requirements.md
└── tasks.md     # created by /speckit-tasks
```

### Source Code (project root)

```text
docker-compose.yml  .env.example  README.md  Makefile
config/         models.yaml  prices.yaml
prompts/        versioned prompts per step
themes/manim-style-ui/
reference/short-video-pipeline/    # copied source of the engine, not executed
src/agentflorence/
├── core/          types, RunConfig, errors, ports
├── workflow/      graph.py  nodes/  state.py  interrupts.py  worker.py  renderer_client.py
├── agents/        angle  planner  critic  scene_writer  reviewer
├── providers/     base  registry  anthropic  gemini  deepseek  openai_compat  search  fake
├── audio/         base  sarvam  elevenlabs  transcribe  align  process  fake
├── observability/ spans  cost  paid_call  logging  mlflow_export
├── storage/       models  artifacts  queue  ledger  migrations/
└── api/           app  routes/  service  client  security
renderer/       engine/  gates/  policy/  server.mjs
ui/             src/
notebooks/      01_run_and_compare.ipynb
tests/          unit/  integration/  contract/  fixtures/
```

**Import rules**: `core` imports no project package. `providers` and `audio` never import `workflow`
or `api`. `api` never imports `workflow` or `agents`; it enqueues jobs. Vendor SDK imports are
allowed only in `providers` and `audio`, and are loaded inside adapter modules.

## Design

### Execution

- One graph definition with two parts: *upstream* (angles, research, plan, critique, approval,
  narration) and *production* (scene, gates, review, render).
- Scene-writer mode: one shared thread runs upstream. When narration freezes, one transaction writes
  the shared manifest and queues one branch per model and repetition.
- End-to-end mode: branches are created after ingest; each runs both parts.
- Pauses are their own nodes with no paid work, because LangGraph re-runs a node on resume. Work is
  saved before the interrupt.

```text
ingest → angles → [pick] → research? → [accept facts] → plan → critique → [approve]
       → narration → narration gates ─fail→ [approve]
       → scene writer ⇄ gates → reviewer (≤2 rounds) → render → video gate → [rate]
```

### No repeated paid calls

1. Build `call_key` from branch, step, input version, logical attempt, turn and operation index.
2. In one transaction: check the job's fence token and limits, reserve the quoted maximum, insert
   the intent.
3. Send once, with SDK retries off.
4. Store the response artifact, then record outcome, usage and settlement together.
5. On replay, a finished key returns the stored result.
6. An intent with no outcome becomes `unknown`: the branch blocks and keeps the reservation until the
   user authorises a new attempt or cancels.

This prevents automatic repeats. It cannot tell whether an unanswered request was billed, and says so.

### Limits

A call is admitted only if spent + reserved + quote ≤ cost limit, a turn remains and working time
remains. No finite dollar quote means no dispatch.

### Concurrency and fair timing

One worker advances one job at a time, so branches do not compete for providers or the renderer.
Branch order is rotated across repetitions. Queue wait, provider time and render time are recorded
separately.

## Phases

Every phase: write the listed tests, see them fail for the expected reason, implement, run
`make test` and `make lint`, review the diff, commit.

**Delegation**: a *design delegate* produces the design notes and an *implementation delegate*
researches and writes code. The coordinating session reviews each delegated change and runs its tests
before committing. No `.env` file or key is given to either. Tool names and commands are kept in the
untracked file `docs/delegation.md`.

| Phase | Design | Implementation |
|---|---|---|
| 0, 5, 7 | Coordinating session | Implementation delegate |
| 1, 2, 3, 4, 6, 8 | Design delegate | Implementation delegate |

### Phase 0: repository, tooling, pins

**Tasks**: `git init`; extend `.gitignore` (`.env`, keys, media, volumes); uv project; ruff, mypy,
pytest with sockets blocked, import-linter; pre-commit and `commit-msg` hooks; Makefile; verify and
pin versions, images by digest and fonts; copy the renderer template to
`reference/short-video-pipeline/` and the theme to `themes/manim-style-ui/`, recording hashes;
`.env.example`; README skeleton.

**Failing tests first**: the hook rejects co-author and assistant-attribution text and accepts a
clean message; a planted bad import fails the contract; an outbound socket in a test fails; every
setting read by the code appears in `.env.example`.

**Files**: `pyproject.toml`, `uv.lock`, `Makefile`, `.pre-commit-config.yaml`, `.githooks/`,
`.gitignore`, `.env.example`, `README.md`, `tests/unit/`, `themes/`, `reference/`.

**Exit**: `make test` and `make lint` pass; both hooks reject a planted bad case.

**Risks**: several tools had releases days ago, so pin exact versions; the local uv is older than the
current release; copied files must be checked for attribution text before the first commit.

### Phase 1: mocked vertical slice

**Tasks**: core types and `RunConfig`; artifact store; schema and migrations; call ledger and spans;
run provenance (FR-035); structured error logs with correlation ids and redaction (FR-043);
fakes and contract suites; graph with angle and approval pauses; job runner; API with local guard;
client, notebook and basic web page (start, pick, approve, play, rate, step metrics); renderer engine
from the reference using a fixed scene and fixture audio; Compose for api, worker, renderer, postgres.

**Failing tests first**: `RunConfig` round-trip; article stored byte for byte; 2-3 angles then
pause; a second or stale decision returns 409; re-running a node does not call the fake again; mock
article to MP4 through the API; a run started by one client is finished by the other; a foreign
origin or host is refused; a logged error carries a correlation id and no key.

**Files**: `core/`, `storage/`, `observability/`, `workflow/`, `agents/`, `providers/{base,fake}`,
`audio/{base,fake}`, `api/`, `renderer/engine/`, `ui/`, `notebooks/`, `docker-compose.yml`.

**Exit**: story 1 scenarios pass in mock mode. Story 1 counts as done only after Phase 2 gates exist.

**Risks**: largest phase; misuse of interrupts repeats work; render time unknown.

### Phase 2: renderer sandbox and gates

**Tasks**: container hardening; blob and job protocol; scene allow-list and resolver plugin; page
policy; protocol-level measurements; all gates; fake writer and reviewer with retries, one fresh
attempt and two fix rounds; gate results in both clients; time a render on Linux.

**Failing tests first**: a passing and failing fixture per gate; overflow returns to the writer;
retry limit then fresh attempt then failure with reason; each forbidden construct is rejected; scene
code cannot reach the network, read the environment or replace the clock hooks; the renderer cannot
reach postgres or the internet; repeated frames are identical.

**Files**: `renderer/{gates,policy,server.mjs}`, `workflow/renderer_client.py`, `agents/`,
`tests/fixtures/scenes/`, `docker-compose.yml`.

**Exit**: story 2; an overflowing scene is blocked; isolation tests pass; Linux render time recorded.

**Risks**: Chromium on arm64; Chrome's own sandbox inside Docker (needs a seccomp profile, otherwise
record the weaker setting); false overlap failures; an allow-list so strict that variety suffers.

### Phase 3: queue, recovery, limits, accounting, history

**Tasks**: leases, heartbeats and fence tokens; shared and branch scopes; reservations and limits;
blocked state and authorised retry; cancel and resume; totals; history and trace in both clients.

**Failing tests first**: kill the worker before intent, after intent, after send, after outcome and
before checkpoint; two admissions cannot share one remaining budget; each limit stops with its
reason; a pause survives restart; totals equal the sum of calls; unknown marks a total incomplete; a
stale worker is refused.

**Files**: `storage/{queue,ledger}.py`, `observability/`, `workflow/worker.py`, `api/routes/`,
`ui/`, `notebooks/`.

**Exit**: killed runs resume and limits stop branches (stories 4 and 3, scenarios 1-3).

**Risks**: races that tests miss; checkpoint and ledger disagreeing.

### Phase 4: model providers, registry, research

**Tasks**: Claude, Gemini, DeepSeek and compatible adapters; registry and price loader with dates
and peak windows; preflight and readiness; configuration panel in both clients; Tavily search adapter and
research pause; opt-in live smoke test.

**Failing tests first**: the contract suite on recorded fixtures per adapter; a multi-turn tool
exchange replays its continuation; unsupported parameters are never sent; peak and dated prices;
missing key, price or capability rejected; degradations recorded; an unsourced addition is dropped; a
rejected one never reaches the plan.

**Files**: `providers/`, `config/`, `prompts/`, `agents/`, `workflow/nodes/`, `api/`, `ui/`,
`notebooks/`, `tests/contract/`.

**Exit**: stories 5 (models) and 7; one live smoke call per configured provider and one search,
after the cost is shown and you agree (under US$0.25 in total).

**Risks**: recorded fixtures drifting from real APIs; fallbacks changing the answering model.

### Phase 5: voice

**Tasks**: Sarvam and ElevenLabs synthesis and transcription; fixed audio processing; alignment and
number normalisation; freezing and versions; voice controls in both clients.

**Failing tests first**: the voice contract suite; identical timing shape; number forms match; audio
over 30 s is rejected before transcription; failure reopens approval; frozen bytes survive resume;
regeneration creates a version; unsupported settings disabled.

**Files**: `audio/`, `config/prices.yaml`, `api/`, `ui/`, `notebooks/`.

**Exit**: story 5 voice scenario; a live check per voice after the cost is shown (under US$0.25).

**Risks**: Sarvam's billing unit; transcription errors on Indian English against a 10% tolerance.

### Phase 6: scene writer and reviewer

**Tasks**: agent loop with native tools and JSON actions; theme context; vision reviewer; written
diagnostics for writers without image input; versioned prompts.

**Failing tests first**: submit, check, stills, fix with the fake; both action forms give the same
operations; writes outside the folder refused; turn limit; history only appended; a reviewer fix is
gated again; unresolved findings shown; assisted flag set.

**Files**: `agents/{scene_writer,reviewer}.py`, `prompts/`, `workflow/nodes/`.

**Exit**: one real video per provider, after the cost is shown and you agree. Each branch is capped
at US$5. The earlier manual Claude session cost about US$2.

**Risks**: quality of non-Claude writers is unknown and is the first research question; theme context
inflates cost; article text that tries to steer the writer.

### Phase 7: complete the web UI

**Tasks**: finish the panel, history, trace and media views; server-sent status; parity audit.

**Failing tests first**: controls generated from the schema with reasons when disabled; every API
command has a client method and a control; events resume after disconnect; status within 5 s.

**Files**: `ui/`, `api/routes/events.py`, `notebooks/`.

**Exit**: the notebook and web UI show identical values for one run.

**Risks**: drift between the form and the schema.

### Phase 8: comparison, export, MLflow, README

**Tasks**: both comparison modes; compare view; JSON and CSV export; MLflow exporter; README checked
on a clean clone.

**Failing tests first**: three fake writers share one audio hash; end-to-end branches keep their own
choices; shared cost counted once; single sample labelled; CSV cells escaped; no secrets in export;
deleting the MLflow volume changes no figure.

**Files**: `workflow/`, `api/`, `observability/mlflow_export.py`, `ui/`, `notebooks/`, `README.md`,
`docker-compose.yml`.

**Exit**: three models give three branches with identical audio side by side; clean-clone setup works.

**Risks**: branch fan-out bugs duplicating work; MLflow host checks refusing calls from the worker.

## Complexity Tracking

No exception to the constitution is requested.
