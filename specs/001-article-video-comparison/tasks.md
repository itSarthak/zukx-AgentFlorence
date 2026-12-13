---

description: "Task list for AgentFlorence article-to-video comparison tool"
---

# Tasks: AgentFlorence Article-to-Video Comparison Tool

**Input**: `specs/001-article-video-comparison/` — [spec.md](spec.md), [plan.md](plan.md),
[research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/),
[quickstart.md](quickstart.md). Constitution: `.specify/memory/constitution.md`.

**Tests**: mandatory (Constitution I). In every phase write the test tasks first, run them, see them
fail for the expected reason, then implement. Tests never open a network connection to a paid or
external API.

**Commits**: each phase ends with `make test` and `make lint` passing, a review of the diff, and
atomic Conventional Commits under the owner's Git identity with no attribution trailers. If a phase
holds several independent changes, commit them separately.

**Paths** are relative to the `AgentFlorence/` directory. Python packages live in
`src/agentflorence/`.

**Owner approval**: a task marked **[OWNER APPROVAL]** spends money. State the expected cost and wait
for a yes before running it.

## Format: `[ID] [P?] [Story?] Description`

- **[P]**: touches different files from its neighbours and depends on no unfinished task
- **[USn]**: user story n in spec.md

## Phase map

| Here | plan.md phase | Delegate roles (see plan.md "Delegation") |
|---|---|---|
| Phase 1 Setup | 0 | Implementation |
| Phase 2 Foundational | 1 | Design, then implementation |
| Phase 3 US1 | 1 | Design, then implementation |
| Phase 4 US2 | 2 | Design, then implementation |
| Phase 5 US3 | 3, 8 | Design, then implementation |
| Phase 6 US4 | 3 | Design, then implementation |
| Phase 7 US5 | 4, 5, 6 | Design (models, writer), implementation |
| Phase 8 US6 | 8 | Design, then implementation |
| Phase 9 US7 | 4 | Implementation |
| Phase 10 Polish | 7, 8 | Implementation |

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: a repository whose rules are enforced before any product code exists.

- [X] T001 Run `git init` in the project root (do not change Git config) and extend `.gitignore`, keeping its existing lines, with `.env`, `.env.*` (allow `.env.example`), `*.key`, `*.pem`, `node_modules/`, `dist/`, `__pycache__/`, `.venv/`, `data/`, `*.mp4`, `*.wav`, `*.mp3`, `pgdata/`
- [X] T002 Create the uv project in `pyproject.toml` with `requires-python = "==3.12.*"`, `src/` layout for package `agentflorence` with subpackages `core agents workflow providers audio observability storage api`, the pins from research.md section 1, and ruff, mypy (strict) and pytest config; commit `uv.lock`
- [X] T003 [P] Create `renderer/package.json` (react 18.3.1, react-dom 18.3.1, framer-motion 15.0.2, vite 8.4.2, puppeteer 26.1.0; `npm test` uses `node --test renderer/test/`) and its lock file
- [X] T004 [P] Create the Vite React TypeScript app skeleton in `ui/package.json`, `ui/tsconfig.json`, `ui/vite.config.ts` (react 19.3.1, @mantine/core 9.9.1, @mantine/hooks 9.9.1, lucide-react 1.91.0, typescript 6.0.3, vitest, testing-library, eslint) and its lock file
- [X] T005 Create `Makefile` with targets `setup`, `test` (pytest, renderer and UI tests), `lint` (ruff, mypy, lint-imports, tsc, eslint), `up`, `down`
- [X] T006 [P] Write failing test `tests/unit/test_commit_msg_hook.py`: the hook exits non-zero for a `Co-Authored-By:` trailer, a "Generated with <assistant>" line and an assistant name credited as author, and zero for a clean Conventional Commit message
- [X] T007 Implement `.githooks/commit-msg` to pass that test (also reject non-Conventional subject lines) and set `core.hooksPath` for this repository in the `make setup` target
- [X] T008 [P] Write failing test `tests/unit/test_import_rules.py`: a temporary module in `core` importing `agentflorence.storage`, and one in `agents` importing `anthropic`, each make `lint-imports` fail
- [X] T009 Implement the contracts in `.importlinter`: `core` imports no project package; `providers` and `audio` never import `workflow` or `api`; `api` never imports `workflow` or `agents`; LLM vendor SDKs (`anthropic`, `google.genai`, `openai`) only in `providers`; voice SDKs (`elevenlabs`, `sarvamai`) only in `audio`
- [X] T010 [P] Write `tests/unit/test_socket_block.py` expecting an outbound connection to fail, then configure pytest-socket in `tests/conftest.py` to block sockets, allowing only `127.0.0.1` for tests marked `integration` (FR-046)
- [X] T011 Create `.pre-commit-config.yaml` running ruff, mypy, lint-imports and, for `ui/` and `renderer/`, eslint and tsc; install it from `make setup`; verify it rejects a planted lint error
- [X] T012 [P] Copy the renderer template from the owner's `short-video-pipeline` skill to `reference/short-video-pipeline/` (exclude `node_modules`, `.env*`, media) and `SKILL/manin-style-ui/` to `themes/manim-style-ui/`; write `themes/MANIFEST.sha256` for both; check both for personal paths and attribution text
- [X] T013 [P] Write failing test `tests/unit/test_env_example.py` (every field of the settings class appears in `.env.example`), then add `src/agentflorence/core/settings.py` and `.env.example` with the variables in contracts/config-files.md and `PROVIDER_MODE=mock`, per-branch limit defaults US$5, 40 turns, 30 minutes, 2 review rounds, 3 gate retries, and empty key values (FR-042)
- [X] T014 Create `docker-compose.yml` with services `api`, `worker`, `renderer`, `postgres`, `mlflow`, `jupyter`, `docker/Dockerfile.python`, `docker/Dockerfile.jupyter`, `renderer/Dockerfile`; publish only api 8000, mlflow 5500 and jupyter 8888 on `127.0.0.1`; networks so that renderer reaches only worker (internal) and postgres only api and worker; provider keys in `worker` only (FR-044, FR-045)
- [X] T015 [P] Create `README.md` with headings for architecture, prerequisites, `.env`, start, web UI, notebook, tests, live checks
- [X] T016 Confirm each pin in research.md section 1 against its registry, record image digests in `docker-compose.yml`, `docker/` and `renderer/Dockerfile`, and note any changed pin in research.md
- [X] T017 Run `make setup test lint`, verify both hooks reject a planted bad case, then commit the setup (`chore: ...`)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: types, storage, accounting, fakes and process skeletons that every story uses.

**⚠️ CRITICAL**: no user story starts before this phase passes.

### Tests (write first)

- [X] T018 [P] Write `tests/unit/test_run_config.py`: round-trip of `RunConfig` with every field of FR-023 (per-step prompts, script and audio settings, models, temperature, max tokens, effort, research flag, voice provider, voice id, pace, stability, other provider settings, comparison mode `single|scene_writer|end_to_end`, shared-step model, limits, repetitions) and its JSON schema export
- [X] T019 [P] Write `tests/unit/test_usage.py` for data-model.md "Token normalisation": disjoint input, cache read, cache write; output includes reasoning; total is unknown when any part is unknown; sums carry an `incomplete` flag and never treat null as zero (FR-033, FR-034)
- [X] T020 [P] Write `tests/unit/test_cost.py`: price chosen by call date and by peak window with `excluded_dates`, explicit 0 is free, missing price raises, non-USD converts with the recorded rate and is unknown without one
- [X] T021 [P] Write `tests/unit/test_logging_redaction.py`: an error log carries operation and correlation id; API keys and tokens are redacted, including in nested fields and exception text (FR-043)
- [X] T022 [P] Write `tests/integration/test_artifacts.py`: same bytes give one SHA-256 entry, content is immutable, a corrupted file is detected on read
- [X] T023 [P] Write `tests/integration/test_schema.py`: migrations apply to an empty database; `call.call_key` unique; one approval per pause; one active job per branch; branch uniqueness per experiment, kind, model and repetition
- [X] T024 [P] Write `tests/integration/test_paid_call.py`: the intent row is committed before the provider is invoked; a finished `call_key` returns the stored response without invoking; an `intended` row found on start becomes `unknown` and is not re-sent; failed calls keep their usage (FR-039, FR-040)
- [X] T025 [P] Write `tests/contract/test_llm_contract.py`, parametrised over adapters, for `capabilities`, `quote`, `generate`, stop reasons, usage lines, `continuation` round-trip and `ProviderError.billing` per contracts/providers.md
- [X] T026 [P] Write `tests/contract/test_voice_contract.py`, parametrised over adapters, for `TTSProvider` and `Transcriber`: quote, wav bytes, characters billed, word timing shape `{text,start,end}`
- [X] T027 [P] Write `tests/integration/test_api_security.py`: unknown `Host`, foreign `Origin`, missing `X-AgentFlorence-Client` and non-JSON bodies are refused on changing requests; no CORS headers (contracts/api.md)

### Implementation

- [X] T028 [P] Implement `RunConfig`, `Limits` and enums in `src/agentflorence/core/run_config.py`
- [X] T029 [P] Implement usage normalisation and aggregation in `src/agentflorence/core/usage.py` and money as `Decimal` in `src/agentflorence/core/money.py`
- [X] T030 [P] Implement error types in `src/agentflorence/core/errors.py` and protocols for artifact store and renderer in `src/agentflorence/core/ports.py`
- [X] T031 [P] Implement structured, redacting logging with correlation ids in `src/agentflorence/observability/logging.py`
- [X] T032 Implement SQLAlchemy models for every table in data-model.md in `src/agentflorence/storage/models.py` and the first Alembic migration in `src/agentflorence/storage/migrations/`
- [X] T033 Implement the content-addressed store on `ARTIFACT_DIR` in `src/agentflorence/storage/artifacts.py`
- [X] T034 Implement the price loader, price-list version and cost calculation in `src/agentflorence/observability/cost.py`; create `config/prices.yaml` with fake-model entries (FR-035)
- [X] T035 Implement the call journal in `src/agentflorence/storage/ledger.py` and `src/agentflorence/observability/paid_call.py`: build `call_key`, commit intent, send once, store response artifact, record outcome and usage lines together, replay finished keys (FR-039)
- [X] T036 Implement attempt and step spans with status, start, end and latency in `src/agentflorence/observability/spans.py` (FR-032)
- [X] T037 [P] Define `LLMProvider`, request, result and `ProviderError` in `src/agentflorence/providers/base.py` and the registry loader for `config/models.yaml` (FR-019) in `src/agentflorence/providers/registry.py`, with SDKs imported only inside adapter modules
- [X] T038 Implement a deterministic, scriptable, priced fake LLM in `src/agentflorence/providers/fake.py` and fake model entries in `config/models.yaml`
- [X] T039 [P] Define `TTSProvider`, `Transcriber`, `SpeechResult` in `src/agentflorence/audio/base.py` and deterministic fakes producing a fixed 25-second wav with word timings in `src/agentflorence/audio/fake.py`
- [X] T040 Implement a single-worker job queue using `FOR UPDATE SKIP LOCKED` in `src/agentflorence/storage/queue.py` and the worker loop in `src/agentflorence/workflow/worker.py`
- [X] T041 Implement graph state and the Postgres checkpointer setup (`.setup()`, `autocommit=True`, `row_factory=dict_row`) in `src/agentflorence/workflow/state.py` and `src/agentflorence/workflow/graph.py`, with separate upstream and production parts
- [X] T042 [P] Implement the FastAPI app, health route and static UI serving in `src/agentflorence/api/app.py`, and the Host, Origin and header checks in `src/agentflorence/api/security.py`
- [X] T043 [P] Implement the typed HTTP client base (sends the required header, raises typed errors with correlation id) in `src/agentflorence/api/client.py`
- [X] T044 [P] Implement the UI shell and API client in `ui/src/main.tsx`, `ui/src/App.tsx`, `ui/src/api/client.ts`
- [X] T045 Run `make test lint`, review, commit (`feat: add core, storage, accounting and fakes`)

**Checkpoint**: accounting and fakes work; stories can start.

---

## Phase 3: User Story 1 - Article to reviewed video (Priority: P1) 🎯 MVP

**Goal**: submit an article, pick an angle, approve the plan, get a narrated 9:16 video and rate it,
in mock mode, from web UI or notebook.

**Independent Test**: with no keys, run spec story 1 scenarios 1-6 (`make e2e-mock`,
`make e2e-parity`). The story counts as done only once Phase 4 gates exist.

### Tests for User Story 1

- [X] T046 [P] [US1] Write `tests/integration/test_article_ingest.py`: Markdown and plain text stored byte for byte; empty and over 50,000 characters refused (FR-001)
- [X] T047 [P] [US1] Write `tests/integration/test_upstream_graph.py`: 2-3 angles then a persisted pause; pick or edit resumes; plan has per-line diagram change, appears, leaves, carries over, colour roles, readout; one critique with no planner history; approval pause; instruction-like text in the article reaches the model only as delimited data (FR-002, FR-004, FR-005, FR-006, FR-041)
- [X] T048 [P] [US1] Write `tests/integration/test_pause_decisions.py`: stale `input_hash` or second different decision gives 409; same decision repeated returns the first result; resuming a node does not call the fake model again
- [X] T049 [P] [US1] Write `tests/integration/test_versions.py`: an edited plan creates a new `plan_version` with parent; narration and timings are frozen and earlier versions stay readable (FR-007, FR-008)
- [X] T050 [P] [US1] Write `tests/integration/test_api_runs.py` for start, inspect, decisions, rating 1-5 only on delivered branches, artifact download with `nosniff`, and the event stream (contracts/api.md) (FR-012, FR-013)
- [X] T051 [P] [US1] Write `renderer/test/engine.test.mjs`: the fixed scene renders 1080x1920 frames at 30 fps from one seekable time value, and the MP4 has H.264, AAC, yuv420p, BT.709 limited range
- [X] T052 [P] [US1] Write `tests/integration/test_e2e_mock.py`: mock article to delivered MP4 through both pauses with per-step metrics, and a run started by one client is approved and inspected by another (FR-011, FR-046)
- [X] T053 [P] [US1] Write `ui/src/features/run/run.test.tsx`: start form, angle pick, plan and script editor, theme and voice choice, approve, video player, step metrics, rating

### Implementation for User Story 1

- [X] T054 [P] [US1] Write versioned prompts in `prompts/angle/`, `prompts/planner/`, `prompts/critic/` (article text delimited as data, never instructions) and a loader recording prompt versions in `src/agentflorence/agents/prompts.py`
- [X] T055 [US1] Implement `src/agentflorence/agents/angle.py` with a validated output schema
- [X] T056 [US1] Implement `src/agentflorence/agents/planner.py` (65-100 words; applies critic findings once) and `src/agentflorence/agents/critic.py` (fresh context)
- [X] T057 [US1] Implement upstream nodes `ingest`, `angles`, `plan`, `critique`, `narration` in `src/agentflorence/workflow/nodes/` and pause nodes with no paid work in `src/agentflorence/workflow/interrupts.py`
- [X] T058 [US1] Implement plan versions, approval records, word-count warning and narration freeze in `src/agentflorence/storage/versions.py`
- [X] T059 [P] [US1] Port the engine from `reference/short-video-pipeline/assets/template/src/` to `renderer/engine/` (single clock, fixed captions, theme tokens, base components, `Scene({time,cues,theme})`, cues from `cues.json`) with a fixed trusted scene in `renderer/engine/fixture/`
- [X] T060 [US1] Implement the Vite programmatic build (no dev server) and PNG-to-ffmpeg export with the settings of `reference/short-video-pipeline/assets/template/scripts/render.mjs` in `renderer/render.mjs`
- [X] T061 [US1] Implement `PUT /blobs`, `POST /jobs`, `GET /jobs/{id}`, `GET /blobs` with hash checks and one job at a time in `renderer/server.mjs` (contracts/renderer.md)
- [X] T062 [US1] Implement `src/agentflorence/workflow/renderer_client.py` and production nodes `render` and `deliver` in `src/agentflorence/workflow/nodes/`, saving a `video` row and provenance (model ids, parameters, prompt, theme, engine, price versions) (FR-011, FR-035)
- [X] T063 [US1] Implement service functions and routes for config schema, themes, runs, pauses, rating, artifacts in `src/agentflorence/api/service.py` and `src/agentflorence/api/routes/`
- [X] T064 [P] [US1] Implement server-sent events with `Last-Event-ID` resume in `src/agentflorence/api/routes/events.py` (FR-047)
- [X] T065 [US1] Add `config_schema`, `themes`, `start`, `inspect`, `pick`, `approve`, `rate`, `artifact`, `wait_for` to `src/agentflorence/api/client.py` (FR-024)
- [X] T066 [US1] Implement run start, pauses, player, metrics and rating screens in `ui/src/features/run/`
- [X] T067 [P] [US1] Create `notebooks/01_run_and_compare.ipynb` with configuration, client calls and display only for the whole story
- [X] T068 [US1] Add `e2e-mock` and `e2e-parity` targets to `Makefile`, document mock start in `README.md`, run `make test lint e2e-mock e2e-parity`, commit

**Checkpoint**: a mock video is produced and rated from either client.

---

## Phase 4: User Story 2 - Only videos that pass the gates (Priority: P1)

**Goal**: scene code runs contained; nothing is delivered unless every gate passes; reviewer doubts
are visible.

**Independent Test**: every gate blocks its bad fixture and passes its good one; `make e2e-gates`
and `make isolation` pass.

### Tests for User Story 2

- [X] T069 [P] [US2] Write `renderer/test/policy.test.mjs` with one fixture per rejected construct in contracts/renderer.md (imports, dynamic import, path escape, symlink, globals, timers, `constructor`, effects, refs, handlers, forbidden elements, wall-clock animation) under `tests/fixtures/scenes/`
- [X] T070 [P] [US2] Write `renderer/test/gates.test.mjs` with a passing and a failing fixture for each of `imports`, `theme`, `determinism`, `network`, `layout` (overflow, text overlap, content below y 1620), `cues`, `numbers`, `video` (FR-014)
- [X] T071 [P] [US2] Write `tests/unit/test_narration_gates.py` with pass and fail cases for `narration` (20-30 s) and `transcript` (at most 10% words differ, all numbers match, "fifty" equals "50") (FR-016)
- [X] T072 [P] [US2] Write `tests/integration/test_isolation.py`: from the renderer no connection to postgres or the internet, no provider key in its environment, non-root, read-only root, and a scene cannot reach the network or reassign the clock hooks (FR-041)
- [X] T073 [P] [US2] Write `tests/integration/test_gate_loop.py` with fake writers: overflow returns the failing frame to the writer; 3 retries, one fresh attempt, then failed with reason and no video; reviewer at most 2 fix rounds, each re-gated; unresolved findings delivered with the video (FR-010, FR-015, FR-017)

### Implementation for User Story 2

- [X] T074 [US2] Implement the syntax-tree allow-list in `renderer/policy/check.mjs` and the resolve-time allow-list plugin in `renderer/policy/resolve-plugin.mjs`; limit to `Scene.jsx` plus 5 helpers, 200 KB
- [X] T075 [US2] Serve the page from memory with CSP `default-src 'none'` and no `eval`, block every other request, map all host names to nothing, lock the clock hooks, use a fresh browser and tmpfs directory per job with a kill deadline, in `renderer/render.mjs`
- [X] T076 [US2] Implement protocol-level measurement (`DOMSnapshot`) of text boxes and visibility for every frame in `renderer/gates/measure.mjs`; a missing measurement fails
- [X] T077 [P] [US2] Implement `renderer/gates/layout.mjs` (x 80-1000, no text overlap, nothing essential below y 1620) and `renderer/gates/numbers.mjs` (every visible number is in the manifest's allowed set, which the worker computes from the plan with `core/numbers.py`)
- [X] T078 [P] [US2] Implement `renderer/gates/theme.mjs` (run `themes/manim-style-ui/scripts/lint-theme.mjs --strict-timeline`), `renderer/gates/cues.mjs`, `renderer/gates/determinism.mjs`, `renderer/gates/network.mjs`
- [X] T079 [P] [US2] Implement `renderer/gates/video.mjs` with ffprobe and loudness checks: h264, aac, yuv420p, tv range, bt709, 1080x1920, 30 fps, duration within 0.15 s of audio, -14 ±1.5 LUFS, peak below -1 dB
- [X] T080 [US2] Assemble the gate report bound to input and output hashes, with cache key of manifest hash plus engine, theme, gate-policy and runtime digests, in `renderer/gates/report.mjs`
- [X] T081 [US2] Harden the `renderer` service in `docker-compose.yml` (non-root, read-only root, tmpfs, CPU, memory about 3 GB, pids, no mounts, no socket) and add `renderer/seccomp.json` for Chrome's sandbox; if it cannot run, record that in research.md (FR-041)
- [X] T082 [P] [US2] Implement number normalisation in `src/agentflorence/core/numbers.py` and the narration and transcript gates in `src/agentflorence/audio/verify.py`
- [X] T083 [US2] Implement the writer loop operations `submit_scene`, `run_checks`, `render_stills` with writes limited to the scene folder, retries and one fresh attempt in `src/agentflorence/agents/scene_writer.py`
- [X] T084 [US2] Implement the reviewer (fresh context, plan and theme checklist, findings, 2 rounds) in `src/agentflorence/agents/reviewer.py`
- [X] T085 [US2] Wire `scene`, `gates`, `review`, `render`, `verify` nodes in `src/agentflorence/workflow/nodes/`, saving `gate_result` and `review_finding`; a narration or transcript failure reopens the approval pause with the reason
- [X] T086 [P] [US2] Add fake writers `good`, `overflow`, `bad_import`, `always_fail` to `src/agentflorence/providers/fake.py`
- [X] T087 [US2] Show gate results, failing frames and unresolved findings in `ui/src/features/run/`, `src/agentflorence/api/routes/runs.py` and `notebooks/01_run_and_compare.ipynb`
- [X] T088 [US2] Time a full render on Linux arm64 and record time and memory in research.md "To measure or confirm"
- [X] T089 [US2] Add `e2e-gates` and `isolation` targets to `Makefile`, update `README.md`, run `make test lint e2e-gates isolation`, commit

**Checkpoint**: stories 1 and 2 are complete. This is the MVP, and model-written code may now run.

---

## Phase 5: User Story 3 - See what every step did and cost (Priority: P2)

**Goal**: history, step-by-step trace, exports and a trace viewer, all from the journal.

**Independent Test**: after a mock run every step and call is in the trace, totals equal the sum of
calls, JSON and CSV hold the same figures.

### Tests for User Story 3

- [X] T090 [P] [US3] Write `tests/integration/test_history.py`: one row per run with date, article, models, voice, status, total cost, input, output, total tokens, total time, active time, rating per delivered video; unknown marks totals incomplete; totals equal sum of `call_usage` (FR-031, FR-033, FR-034)
- [X] T091 [P] [US3] Write `tests/integration/test_trace.py`: every step, attempt, model, tool, synthesis, transcription and render call with status, times, inputs, outputs, errors and media links; continuation data is absent (FR-032)
- [X] T092 [P] [US3] Write `tests/integration/test_export.py`: JSON run export and history CSV match the API figures, CSV cells starting with `= + - @` are escaped, no key or secret appears (FR-036, FR-042)
- [X] T093 [P] [US3] Write `tests/integration/test_mlflow_export.py`: spans are exported from the journal, an exporter failure does not fail a run, and removing MLflow data changes no figure (FR-037)
- [X] T094 [P] [US3] Write `ui/src/features/history/history.test.tsx` for the table, unknown values, row click to trace and export buttons

### Implementation for User Story 3

- [X] T095 [US3] Implement aggregation per step, branch and run, working time and active time (data-model.md "Times") in `src/agentflorence/observability/aggregate.py`
- [X] T096 [US3] Implement history, trace and export routes in `src/agentflorence/api/routes/history.py` and add `runs`, `trace`, `export_run`, `export_history` to `src/agentflorence/api/client.py`
- [X] T097 [US3] Implement history table, trace tree with prompts, outputs, stills, audio, video, errors and metrics, and export buttons in `ui/src/features/history/`
- [X] T098 [P] [US3] Add history, trace and export cells to `notebooks/01_run_and_compare.ipynb`
- [X] T099 [P] [US3] Implement the after-the-fact exporter in `src/agentflorence/observability/mlflow_export.py` and configure the `mlflow` service in `docker-compose.yml` with `--allowed-hosts "mlflow:5000,localhost:*"`
- [X] T100 [US3] Update `README.md`, run `make test lint`, commit

---

## Phase 6: User Story 4 - Stay within limits and survive restarts (Priority: P2)

**Goal**: hard cost, turn and time limits; crash recovery without paying twice.

**Independent Test**: `make e2e-limits` and `make e2e-recovery` pass with priced fake calls.

### Tests for User Story 4

- [ ] T101 [P] [US4] Write `tests/integration/test_limits.py`: a call is admitted only if spent + reserved + quote is within the cost limit, a turn and working time remain; two concurrent admissions cannot share one budget; unknown usage counts at the quoted maximum for enforcement only; no finite quote means no dispatch; shared steps have their own limits; time paused or queued is not counted (FR-038)
- [ ] T102 [P] [US4] Write `tests/integration/test_recovery.py`: kill the worker before intent, after intent, after send, after outcome and before checkpoint; finished calls never repeat; an unanswered call blocks the branch until authorised; an unavailable renderer is retried then fails with a reason without repeating paid calls (FR-040)
- [ ] T103 [P] [US4] Write `tests/integration/test_leases.py`: expired lease is reclaimed, a stale fence token is refused, a pause survives a full restart with the same content, cancel and resume work

### Implementation for User Story 4

- [ ] T104 [US4] Add leases, heartbeats and fence tokens to `src/agentflorence/storage/queue.py` and `src/agentflorence/workflow/worker.py`
- [ ] T105 [US4] Add reservations, settlement and limit checks with stop reasons to `src/agentflorence/storage/ledger.py` and `src/agentflorence/observability/paid_call.py`
- [ ] T106 [US4] Implement `stopped_limit`, `blocked_unknown_call`, `cancelled` transitions, in-flight deadlines and authorised retry as a new call key in `src/agentflorence/workflow/graph.py` and `src/agentflorence/storage/ledger.py`
- [ ] T107 [US4] Add cancel, resume and retry routes in `src/agentflorence/api/routes/control.py` and `cancel`, `resume`, `authorize_retry` to `src/agentflorence/api/client.py` (FR-013)
- [ ] T108 [US4] Add limit inputs, stop reason, blocked-call notice and controls to `ui/src/features/run/` and `notebooks/01_run_and_compare.ipynb`
- [ ] T109 [US4] Add `e2e-limits` and `e2e-recovery` targets to `Makefile`, update `README.md`, run `make test lint e2e-limits e2e-recovery`, commit

**Checkpoint**: real paid calls may now be made.

---

## Phase 7: User Story 5 - Real models and voices (Priority: P2)

**Goal**: choose DeepSeek, Gemini, Claude or a compatible endpoint and Sarvam or ElevenLabs, and
tune them from one panel.

**Independent Test**: a custom model entry appears without code change; unsupported controls are
disabled with a reason; an unusable selection is refused before spending.

**Depends on**: US2 (Phase 4) and US4 (Phase 6) complete. Fixtures are first written from official API references
under `tests/fixtures/providers/` and replaced by recorded ones after approved live checks, with keys
removed.

### Models: tests

- [ ] T110 [P] [US5] Write `tests/contract/test_anthropic_adapter.py`, running the shared LLM contract plus: explicit effort, no temperature or thinking budget, `output_config.format`, strict tools with auto choice, SDK retries off, refusal, fallback `usage.iterations` priced per model and branch marked (research.md section 3, contracts/providers.md)
- [ ] T111 [P] [US5] Write `tests/contract/test_gemini_adapter.py`, running the shared contract plus: `thinking_level`, temperature disabled on 3.6 Flash and newer, signed thought parts replayed unchanged, usage mapping
- [ ] T112 [P] [US5] Write `tests/contract/test_deepseek_adapter.py`, running the shared contract plus: `json_object` only, `reasoning_content` replayed with tools, cache hit and miss mapping, peak and off-peak price
- [ ] T113 [P] [US5] Write `tests/contract/test_openai_compat_adapter.py`, running the shared contract plus: only declared capabilities used, missing usage stays unknown
- [ ] T114 [P] [US5] Write `tests/integration/test_preflight.py`: each row of contracts/config-files.md "Preflight rules", stale or missing readiness rejects live start, degradations recorded on the run (FR-020, FR-021)

### Models: implementation

- [ ] T115 [P] [US5] Implement `src/agentflorence/providers/anthropic.py`
- [ ] T116 [P] [US5] Implement `src/agentflorence/providers/gemini.py`
- [ ] T117 [P] [US5] Implement `src/agentflorence/providers/deepseek.py`
- [ ] T118 [P] [US5] Implement `src/agentflorence/providers/openai_compat.py`
- [ ] T119 [US5] Add bounded retry of transient errors, each retry a new journaled call, to `src/agentflorence/observability/paid_call.py`
- [ ] T120 [US5] Add real model entries with capabilities and `reviewer` to `config/models.yaml` and dated prices, peak windows and `excluded_dates` to `config/prices.yaml`, confirmed against each official pricing page (FR-018, FR-019)
- [ ] T121 [US5] Publish key presence (never values) from the worker to `readiness` in `src/agentflorence/workflow/worker.py` and implement preflight in `src/agentflorence/api/service.py` and `routes/preflight.py`
- [ ] T122 [US5] Extend the config schema route with per-model control support and disabled reasons in `src/agentflorence/api/routes/config.py`; add `models`, `preflight` to `src/agentflorence/api/client.py`
- [ ] T123 [US5] Build the full configuration panel from the schema (prompts, models, temperature, max tokens, effort, limits, shared-step model) in `ui/src/features/config/` with `ui/src/features/config/config.test.tsx` written first, and add the same settings to `notebooks/01_run_and_compare.ipynb` (FR-023)

### Voice: tests

- [ ] T124 [P] [US5] Add Sarvam and ElevenLabs cases to `tests/contract/test_voice_contract.py`: identical timing shape, characters billed, only supported settings sent (FR-022)
- [ ] T125 [P] [US5] Write `tests/integration/test_narration_pipeline.py`: processing keeps raw and processed bytes; audio over 30 s is rejected before transcription; each request is its own journaled call; changed silence or tempo discards provider timings; failure reopens approval; frozen bytes survive resume

### Voice: implementation

- [ ] T126 [P] [US5] Implement synthesis (`bulbul:v4-flash`, `bulbul:v3`) and transcription (`saaras:v4`, word timestamps) in `src/agentflorence/audio/sarvam.py`
- [ ] T127 [P] [US5] Implement `with-timestamps` synthesis and `scribe_v3` transcription in `src/agentflorence/audio/elevenlabs.py`
- [ ] T128 [P] [US5] Implement fixed two-pass loudness and silence processing, as in `reference/short-video-pipeline/assets/template/scripts/tts.mjs`, in `src/agentflorence/audio/process.py`
- [ ] T129 [US5] Implement word alignment to script words for both providers in `src/agentflorence/audio/align.py` and the synthesize, check, transcribe, align, verify, freeze sequence in `src/agentflorence/workflow/nodes/narration.py`
- [ ] T130 [US5] Add voice prices to `config/prices.yaml`, voice controls to `ui/src/features/config/` and the notebook, and provider settings to the config schema

### Scene writer and reviewer with real models: tests

- [ ] T131 [P] [US5] Write `tests/integration/test_writer_tools.py`: native tool calls and validated JSON actions map to the same operations; tool inputs are validated; history is append-only; turn limit stops the loop; a writer without image input receives written diagnostics and the run is marked assisted; theme version is recorded (FR-009, FR-021)

### Scene writer and reviewer: implementation

- [ ] T132 [P] [US5] Write `prompts/scene_writer/` and `prompts/reviewer/` with the scene rules of contracts/renderer.md and theme context loader in `src/agentflorence/agents/theme_context.py` (tokens, component reference, checklist)
- [ ] T133 [US5] Extend `src/agentflorence/agents/scene_writer.py` with native tools, JSON actions, continuation replay and image input
- [ ] T134 [US5] Extend `src/agentflorence/agents/reviewer.py` to use the fixed vision model and give written diagnostics to writers without image input

### Live checks

- [ ] T135 [US5] Add `live-smoke` to `Makefile` and `tests/live/test_smoke.py` marked `live`, excluded from `make test`, printing expected cost and stopping unless `CONFIRM=1`
- [ ] T136 [US5] **[OWNER APPROVAL]** Run one smoke call per configured model and voice provider with `tests/live/test_smoke.py` (expected under US$0.50 in total); record sanitised fixtures in `tests/fixtures/providers/` and fix contract differences in the adapters
- [ ] T137 [US5] **[OWNER APPROVAL]** Produce one real video per writer (Claude, Gemini, DeepSeek), each capped at US$5; record cost, tokens, time, gate failures and render result in research.md
- [ ] T138 [US5] Update `README.md` (keys, live mode), run `make test lint`, commit

---

## Phase 8: User Story 6 - Compare models and voices (Priority: P2)

**Goal**: run several models on the same material and compare 2-4 results side by side.

**Independent Test**: three fake writers give three branches with one audio hash (`make e2e-compare`).

### Tests for User Story 6

- [ ] T139 [P] [US6] Write `tests/integration/test_fanout.py`: scene-writer mode forks after frozen narration with identical plan, audio, timings, theme, limits, reviewer; one user-picked model does shared steps; end-to-end forks after ingest with independent choices; one branch per model and repetition even if fan-out replays; one failed branch leaves others intact (FR-025, FR-026, FR-027)
- [ ] T140 [P] [US6] Write `tests/integration/test_compare.py`: 2-4 items only; shared cost counted once; differences and per-step cost and time; mode, human edits, assistance, retry limits and sample count; single-sample label and warning below 3; branches run one at a time in rotated order (FR-028, FR-029, FR-030)
- [ ] T141 [P] [US6] Write `ui/src/features/compare/compare.test.tsx`

### Implementation for User Story 6

- [ ] T142 [US6] Implement the transactional fan-out with shared manifest and `run_order` rotation in `src/agentflorence/workflow/fanout.py`
- [ ] T143 [US6] Implement comparison queries in `src/agentflorence/observability/compare.py`, route `src/agentflorence/api/routes/compare.py` and client `compare`
- [ ] T144 [US6] Implement model multi-select, repetitions, mode choice, per-branch pauses and the side-by-side view with synced videos in `ui/src/features/compare/`
- [ ] T145 [P] [US6] Add comparison cells to `notebooks/01_run_and_compare.ipynb`
- [ ] T146 [US6] Add `e2e-compare` to `Makefile`, update `README.md`, run `make test lint e2e-compare`, commit

---

## Phase 9: User Story 7 - Sourced research additions (Priority: P3)

**Goal**: optional facts from outside the article, each with a source, chosen at their own pause.

**Independent Test**: accept one addition and reject another; only the accepted one reaches the plan.

**Depends on**: Phase 6 (paid search calls are limited and journaled).

### Tests for User Story 7

- [ ] T147 [P] [US7] Write `tests/contract/test_search_contract.py` for `SearchProvider` (quote, hits with url, title, snippet) over the fake and Tavily with recorded fixtures
- [ ] T148 [P] [US7] Write `tests/integration/test_research.py`: off gives exactly two pauses; on pauses before planning; additions without a URL from the hits are dropped; rejected ones never reach the plan and are not asked again; search is journaled, priced and limited; all branches use the same service; missing key rejected at preflight; a failed or rate-limited search leaves a clear error (FR-003, FR-003a)

### Implementation for User Story 7

- [ ] T149 [P] [US7] Implement `SearchProvider`, the Tavily basic-search adapter and fake in `src/agentflorence/providers/search.py` with its price in `config/prices.yaml` and `TAVILY_API_KEY` in `.env.example` (worker only)
- [ ] T150 [US7] Implement the research node, `research_addition` records and its pause in `src/agentflorence/workflow/nodes/research.py` with prompt `prompts/research/`
- [ ] T151 [US7] Add the research decision to `src/agentflorence/api/routes/pauses.py`, `decide_research` to the client, the toggle and accept/reject screen to `ui/src/features/run/research.tsx`, and notebook cells
- [ ] T152 [US7] **[OWNER APPROVAL]** Run one live search (expected US$0.008 or free tier) and record a sanitised fixture in `tests/fixtures/providers/search/`
- [ ] T153 [US7] Update `README.md`, run `make test lint`, commit

---

## Phase 10: Polish & Cross-Cutting Concerns

- [ ] T154 [P] Write `tests/integration/test_parity.py`: every endpoint in contracts/api.md has a client method and a UI call, and web and notebook figures for one run are identical (FR-024)
- [ ] T155 [P] Write `tests/integration/test_responsiveness.py`: during a render, API actions answer within 1 s and status events arrive within 5 s (FR-047)
- [ ] T156 [P] Write `tests/integration/test_secrets.py`: after a full run with marker values as keys, no marker appears in logs, database, artifacts, exports or MLflow (FR-042)
- [ ] T157 Fix any gap those three tests find in `src/agentflorence/api/`, `ui/src/` or `notebooks/`
- [ ] T158 Complete `README.md` (architecture, prerequisites, `.env`, Compose, web UI, notebook, tests, live checks)
- [ ] T159 Follow `specs/001-article-video-comparison/quickstart.md` on a fresh clone, run scenarios 1-6, confirm a first mock video within 30 minutes, and record the result in quickstart.md
- [ ] T160 Run `make test lint isolation` and commit

---

## Dependencies & Execution Order

```text
Setup → Foundational → US1 → US2 ─┬→ US3
                                  └→ US4 ─┬→ US5
                                          ├→ US6
                                          └→ US7
US3, US5, US6, US7 → Polish
```

- US1 and US2 close together: US1 is not done until its video is gated.
- No model-written code runs before US2 is complete.
- No real paid call is made before US4 is complete.
- US3 and US4 may run in parallel; both touch `ui/src/features/run/` and the client, so merge in turn.
- US7 needs US4 only, but is P3.
- US6 needs US4; its end-to-end fakes do not need US5.

### Within each story

Tests first and failing → types and storage → agents and adapters → workflow nodes → API and client
→ web UI and notebook → checks and commit.

## Parallel Examples

```text
US1: the eight test tasks; then prompts, angle agent, planner and critic, engine port
US2: the five test tasks; then gate modules layout/numbers, theme/cues/determinism/network, video
US3: the five test tasks; then notebook cells and the MLflow exporter
US4: the three test tasks
US5: per-provider contract cases; then the four model adapters; then Sarvam, ElevenLabs, processing
US6: the three test tasks
US7: contract and integration tests; then the search adapter
```

## Implementation Strategy

1. **MVP**: Setup, Foundational, US1, US2. A contained, gated mock video from either client, with no
   keys and no spend. Stop and check it.
2. **Make real calls safe**: US3 and US4.
3. **Answer the research questions**: US5 (first real videos), then US6 (comparison).
4. **Optional**: US7, then Polish.

## Notes

- A test that passes before its implementation exists is wrong; fix the test.
- Commit each verified milestone; never commit `.env`, keys, media or database volumes.
- Give no `.env` file or key to a delegate, and run the tests of every delegated change.
