# Feature Specification: AgentFlorence Article-to-Video Comparison Tool

**Feature Branch**: `001-article-video-comparison`

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "Build AgentFlorence: a local, single-user research tool that turns a
written article into a 20-30 second vertical (1080x1920) explainer video with narration, using an
agent workflow, and lets the user compare LLMs and voices on quality, cost, tokens and time."

## Purpose

Find out which models produce good videos reliably, what each video costs, and where time and money
go, before building the feature into a publishing product.

The only user is one developer-researcher working on their own machine. There are no accounts.

### Terms

- **Run**: one article processed under one configuration. It is one row in the history.
- **Branch**: one execution path inside a run, for one model selection and one repetition. A run has
  one or more branches, and each delivered video belongs to one branch.
- **Shared steps**: steps done once per run, before it splits into branches.
- **Pause**: a point where the run waits for the user.
- **Gate**: an automated pass or fail check that a video must pass before delivery.
- **Mock mode**: the whole workflow running on stand-in model, voice and search services, with no
  keys and no spend.

## User Scenarios & Testing *(mandatory)*

Every story applies to both the web UI and the notebook. A story is not complete until both can do
it.

### User Story 1 - Turn an article into a reviewed video (Priority: P1)

The researcher supplies an article, picks one of the proposed angles, reviews and edits the plan and
script, approves it with a theme and voice, and receives a narrated vertical video that they can
rate.

**Why this priority**: This is the core workflow. Cost, comparison and history have nothing to
measure without it.

**Independent Test**: In mock mode with no API keys, submit an article, act at both pauses, and
confirm that a video is delivered with per-step metrics and can be rated.

**Acceptance Scenarios**:

1. **Given** mock mode and a Markdown article, **When** the user submits it, **Then** the article is
   stored unchanged and 2-3 angles are offered, and the run waits.
2. **Given** the angle pause, **When** the user picks or edits an angle, **Then** a plan is written,
   critiqued once, and the run waits for approval.
3. **Given** the approval pause, **When** the user edits the script, picks a theme and a voice and
   approves, **Then** narration and word timings are produced from the approved text and frozen.
4. **Given** an approved plan, **When** production finishes, **Then** a playable 1080x1920 video of
   20-30 seconds is shown with per-step and total metrics.
5. **Given** a delivered video, **When** the user rates it 1-5 and adds a note, **Then** the rating
   appears in the history.
6. **Given** a run started in the web UI, **When** the user opens, approves and inspects it from the
   notebook, **Then** both show the same run, and the same holds in the other direction.

---

### User Story 2 - Deliver only videos that pass the gates (Priority: P1)

The researcher can trust that any delivered video meets the format, layout, timing and safety rules,
and that any doubt the reviewer still has is visible.

**Why this priority**: Quality comparisons are meaningless if broken videos count as results, and
generated code must be contained from the first video.

**Independent Test**: Feed one deliberately failing example to each gate and confirm that each is
blocked, while one good example passes all of them.

**Acceptance Scenarios**:

1. **Given** a scene with overflowing text, **When** the gates run, **Then** the video is blocked and
   the failure is sent back to the scene writer with what failed and where.
2. **Given** gates still failing at the retry limit, **When** the one fresh attempt also fails,
   **Then** the branch is marked failed with the reason and no video is delivered.
3. **Given** a video that passes the gates, **When** the reviewer still objects after 2 fix rounds,
   **Then** the video is delivered with the unresolved opinions shown beside it.
4. **Given** generated scene code that tries to reach the network or read a key, **When** it runs,
   **Then** the attempt fails and nothing is exposed.

---

### User Story 3 - See what every step did and what it cost (Priority: P2)

The researcher browses past runs, opens any run to trace it step by step, and exports the data.

**Why this priority**: Knowing where time and money go is one of the two reasons the tool exists.

**Independent Test**: After a mock run, check that every step, call and render appears in the trace,
that totals equal the sum of their parts, and that both exports contain the same figures.

**Acceptance Scenarios**:

1. **Given** completed runs, **When** the user opens the history, **Then** each run is one row with
   date, article, models, voice, status, total cost, input, output and total tokens, total time,
   active time and rating.
2. **Given** the history, **When** the user selects a row, **Then** they see every step, attempt,
   model call, tool call, narration synthesis and render, with prompts, outputs, stills, audio,
   video, errors, tokens, cost and latency.
3. **Given** a call whose usage or price was not reported, **When** it is shown or totalled, **Then**
   it reads as unknown and the total is marked incomplete.
4. **Given** any run, **When** the user exports it, **Then** they get the run as JSON, and the
   history can be exported as CSV.

---

### User Story 4 - Stay within limits and survive restarts (Priority: P2)

The researcher sets limits before a run and can stop or restart the tool without losing work or
paying twice.

**Why this priority**: Real models cannot be used safely until spend is bounded and recoverable.

**Independent Test**: In mock mode with priced stand-in calls, set a low cost limit and confirm the
branch stops; kill the worker mid-run, restart it and confirm no completed paid call repeats.

**Acceptance Scenarios**:

1. **Given** a branch that reaches its cost, turn or time limit, **When** the limit is hit, **Then**
   the branch stops and says which limit it reached.
2. **Given** a run in progress, **When** the worker is killed and restarted, **Then** the run resumes
   from the last completed step without repeating a completed paid call.
3. **Given** a paid call that was sent but has no recorded outcome after a crash, **When** the run
   resumes, **Then** the call is not repeated silently: the branch waits and tells the user.
4. **Given** a run waiting at a pause, **When** the whole tool is restarted, **Then** the pause is
   still there with the same content.

---

### User Story 5 - Choose real models and voices and tune them (Priority: P2)

The researcher picks language models and a voice provider, adds their own compatible endpoint, and
edits prompts, parameters and limits from one panel.

**Why this priority**: Real providers are needed to answer the research questions, after the
workflow, gates and limits have been proven in mock mode.

**Independent Test**: Add a custom model entry, select it, and confirm that the panel enables only
what it supports and that an unsupported selection is refused before anything is spent.

**Acceptance Scenarios**:

1. **Given** a model registry entry for a new compatible endpoint, **When** the user opens the panel,
   **Then** the model is selectable without any code change.
2. **Given** a model that does not support temperature, **When** it is selected, **Then** the control
   is disabled with an explanation.
3. **Given** a selection lacking a capability a step needs, **When** the user tries to start, **Then**
   the run is rejected, or clearly states how it will be degraded, before any paid call.
4. **Given** a scene writer without image input, **When** it works, **Then** it receives written
   diagnostics from the fixed reviewer and the result is marked as assisted.
5. **Given** either voice provider, **When** narration is produced, **Then** the rest of the workflow
   receives word timings in the same shape and only that provider's settings are enabled.

---

### User Story 6 - Compare models and voices fairly (Priority: P2)

The researcher runs several models on the same material and compares the results side by side.

**Why this priority**: This answers which model to use. It depends on stories 1 to 5.

**Independent Test**: In mock mode, select three stand-in models and confirm that three branches
share identical frozen audio and appear side by side.

**Acceptance Scenarios**:

1. **Given** scene-writer comparison with three models, **When** the plan is approved, **Then** three
   branches start with the same plan, audio, theme, limits and reviewer.
2. **Given** end-to-end comparison, **When** the run starts, **Then** branches split at the article,
   and each records its own choices at both pauses.
3. **Given** 2-4 selected runs or branches, **When** the user compares them, **Then** they see metrics
   with differences, per-step cost and time, outputs and videos, with mode, human edits, assistance,
   retry limits and sample count beside any score.
4. **Given** shared steps, **When** costs are totalled, **Then** shared cost appears once and branch
   costs appear separately.

---

### User Story 7 - Add sourced facts beyond the article (Priority: P3)

The researcher may ask for additions from outside the article and decides, at a pause of its own,
which ones enter the video.

**Why this priority**: It is optional, and a good video can be made from the article alone.

**Independent Test**: With research on, accept one proposed addition and reject another, and confirm
that only the accepted one appears in the plan and script.

**Acceptance Scenarios**:

1. **Given** research is off, **When** a run proceeds, **Then** nothing from outside the article is
   proposed and there are exactly two pauses.
2. **Given** research is on and an angle is chosen, **When** additions are proposed, **Then** each
   shows a source URL and the run waits, before any plan is written, for the user to accept or
   reject them.
3. **Given** accepted and rejected additions, **When** the plan is written, **Then** it uses only
   accepted ones, and the user is not asked about them again at plan approval.
4. **Given** a proposed addition without a source URL, **When** results are collected, **Then** it is
   not offered.
5. **Given** research is on, **When** runs use different models, **Then** all of them search through
   the same fixed search service.

### Edge Cases

- The article is empty, too short to support one idea, or larger than the accepted size.
- The article contains text that reads as instructions to a model. It is treated as content only.
- A plan has fewer than 65 or more than 100 script words, including after the user's edits.
- Narration comes out shorter than 20 or longer than 35 seconds.
- The spoken transcript differs from the approved script by more than the tolerance.
- A required API key is missing for a selected model or voice.
- A provider times out, rate-limits or returns malformed output.
- A provider reports no usage, or a model entry has no price for the date of the call.
- A limit is reached in the middle of a step, or during the shared steps.
- One branch fails while others succeed. The successful ones remain comparable.
- The renderer is unavailable.
- The user never returns to a pause. The run waits without consuming its time limit.
- The user wants to change an approved plan or frozen narration.
- All research additions are rejected, or none are found. The plan is written from the article
  alone.
- Research is on and the search service has no key, fails or is rate-limited.

## Requirements *(mandatory)*

### Functional Requirements

**Workflow**

- **FR-001**: The system MUST accept an article as Markdown or pasted text and store it unchanged.
- **FR-002**: The system MUST propose 2-3 angles, each one idea that fits 20-30 seconds, and MUST
  wait until the user picks or edits one.
- **FR-003**: The system MUST offer optional research, off by default. When it is on, the system
  MUST propose additions for the chosen angle and wait, before writing the plan, for the user to
  accept or reject them. Each addition MUST have a source URL and is excluded unless accepted.
- **FR-003a**: All research MUST use one fixed search service, whatever models are selected. Each
  search MUST be recorded, priced and counted against the limits like any other paid call.
- **FR-004**: The system MUST write a plan with script lines of about 65-100 words in total and, for
  each line, what the single diagram does, what appears, leaves and carries over, its colour roles
  and its on-screen readout.
- **FR-005**: The system MUST have the plan critiqued once by a reviewer that has not seen how the
  plan was produced.
- **FR-006**: The system MUST wait while the user edits the plan or script, picks a theme and a
  voice, and approves.
- **FR-007**: The system MUST produce narration and word-level timings from the approved script and
  freeze the plan, audio and timings.
- **FR-008**: Frozen items MUST change only through an explicit user action that creates a new
  version; earlier versions MUST remain viewable.
- **FR-009**: A scene-writer agent MUST produce the scene code, render still frames, inspect them and
  fix problems, within the branch limits.
- **FR-010**: A reviewer with a fresh context MUST check frames against the plan and theme checklist,
  with at most 2 fix rounds. Every fix MUST pass the gates again.
- **FR-011**: The system MUST render the final video, verify it, and present it with per-step and
  total metrics.
- **FR-012**: The user MUST be able to rate each delivered video from 1 to 5 with a note.
- **FR-013**: The user MUST be able to start, pick, decide on research additions, approve, cancel,
  resume and inspect a run.

**Gates**

- **FR-014**: Delivery MUST require every gate to pass on a clean copy of the fixed engine: theme
  rules; allowed imports only; no wall-clock animation; no network access from scene code; no text
  overflow or overlap; nothing essential in the bottom 300 px; narration of 20-35 seconds (scripts aim for
  20-30; up to 35 is accepted);
  transcript matching the script within the configured tolerance; cues in order; every on-screen
  number present in the approved plan; and video codec, pixel format, colour range, frame size,
  frame rate, duration and loudness.
- **FR-015**: A gate failure MUST return a specific reason to the scene writer. At the retry limit
  the system MUST allow one fresh attempt and then fail the branch with the reason.
- **FR-016**: Narration and transcript gates MUST run when narration is produced, so that a bad take
  is caught before scene writing begins.
- **FR-017**: Unresolved reviewer opinions MUST be shown with the delivered video.

**Models and voices**

- **FR-018**: The user MUST be able to select one or more models per run from DeepSeek, Gemini,
  Claude and user-added OpenAI-compatible endpoints.
- **FR-019**: A model registry entry MUST hold: id, provider, endpoint, name of the environment
  variable with the API key, capabilities (image input, native tool calls, structured output,
  supported parameters, effort or thinking options), expected output schema or type, and prices with
  effective dates.
- **FR-020**: Before a run starts, the system MUST reject a selection lacking a needed capability, or
  state exactly how it will be degraded and record that with the run.
- **FR-021**: A scene writer without image input MUST receive written diagnostics from the fixed
  reviewer, and the run MUST record that help.
- **FR-022**: The user MUST be able to choose Sarvam AI or ElevenLabs per run. Both MUST give the
  rest of the system word timings in the same shape.
- **FR-023**: The configuration panel MUST cover: system and user prompts per step; narration script
  and audio prompt settings; model selection; temperature where supported (otherwise disabled with an
  explanation); maximum tokens; effort; research on or off; voice provider, voice id, pace, stability and other provider
  settings (only supported ones enabled); comparison mode; cost, turn and time limits; repetitions.
- **FR-024**: The web UI and notebook MUST offer the same controls and commands and act on the same
  runs.

**Comparison**

- **FR-025**: Scene-writer comparison MUST branch after approval and narration, so every model gets
  the same plan, audio, theme, limits and reviewer. The user picks one model for the shared steps;
  the compared models differ only as scene writers.
- **FR-026**: End-to-end comparison MUST branch at the article and record each branch's human
  choices.
- **FR-027**: Each repetition of each model MUST be its own branch.
- **FR-028**: Shared costs MUST be shown once and branch costs separately.
- **FR-029**: The user MUST be able to compare 2-4 runs or branches side by side: a metrics table
  with differences, per-step cost and time, outputs and videos.
- **FR-030**: Every comparison MUST show its mode, human edits, reviewer assistance, retry limits and
  sample count beside any score, and MUST label a ranking that rests on a single sample.

**History and accounting**

- **FR-031**: The history MUST show one row per run with date, article, models, voice, status, total
  cost, input, output and total tokens, total time, active time and rating per delivered video.
- **FR-032**: The trace MUST record every step, attempt, model call, tool call, narration synthesis,
  transcription and render with status, start, end, latency, inputs, outputs and errors.
- **FR-033**: The system MUST record input, cached input, output, reasoning and total tokens, and
  cost, per call and aggregated per step, branch and run, including failed attempts and retries.
- **FR-034**: Unknown usage or price MUST be recorded and shown as unknown, never as zero.
- **FR-035**: Each run MUST record model ids, parameters, prompt versions, theme version, renderer
  version and price-list version.
- **FR-036**: The user MUST be able to export a run as JSON and the history as CSV.
- **FR-037**: The accounting record MUST stay complete if the separate trace viewer is lost.

**Limits, recovery and safety**

- **FR-038**: Every branch, and the shared steps of a run, MUST have a maximum cost, number of agent
  turns and elapsed working time. Reaching one MUST stop that work and record why.
- **FR-039**: A paid call MUST be recorded as intended before it is sent.
- **FR-040**: Runs MUST survive a restart and resume from the last completed step without repeating a
  completed paid call. A call with an unknown outcome MUST NOT be repeated without the user's say.
- **FR-041**: Article text and model output MUST be treated as untrusted. Generated scene code MUST
  run only in an isolated environment with no secrets, no external network and bounded resources.
- **FR-042**: API keys MUST come only from environment settings and MUST NOT appear in logs, traces,
  stored records or exports.
- **FR-043**: Errors MUST be logged with an operation, a correlation id and redacted sensitive
  values.
- **FR-044**: All services MUST be reachable only from the local machine.

**Operation**

- **FR-045**: One command MUST start the whole tool on a fresh machine with a filled settings file.
- **FR-046**: Mock mode MUST run the whole workflow with no API keys and no spend.
- **FR-047**: The web UI MUST stay responsive while jobs run and MUST show status changes without a
  reload.

### Key Entities

- **Article**: The submitted text, unchanged, identified by its content.
- **Run**: One article under one configuration, with comparison mode, shared items and branches.
- **Branch**: One model selection and repetition, with status, limits, stop reason and rating.
- **Run configuration**: Every user-controllable setting, identical from web UI and notebook.
- **Angle**: One proposed idea for the video, and the user's choice or edit of it.
- **Research addition**: A proposed fact with its source URL and the user's decision, taken before
  the plan is written.
- **Plan**: Versioned script lines with the diagram behaviour for each line.
- **Approval**: A user decision tied to the exact version approved.
- **Narration**: Frozen audio and word timings for one approved script and voice setting.
- **Step attempt**: One try of one workflow step, with status, timing and errors.
- **Call record**: One model, tool, voice, transcription or render call, with usage and cost.
- **Gate result**: Pass or fail for one gate on one attempt, with the reason.
- **Review finding**: A reviewer opinion and whether it was resolved.
- **Video**: A delivered file and the branch it came from.
- **Model entry**: A model's connection details, capabilities and dated prices.
- **Theme**: A versioned visual rule set that scenes must follow.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a fresh machine, the user produces a first mock video within 30 minutes of starting
  to follow the written setup instructions, with no API keys and zero spend.
- **SC-002**: 100% of delivered videos pass every gate, and every gate has been shown to reject a
  bad example.
- **SC-003**: 100% of calls in a run appear in its trace with a cost or an explicit "unknown", and
  run totals equal the sum of the calls.
- **SC-004**: Across a restart forced during each workflow step, no completed paid call is repeated.
- **SC-005**: No paid call starts after a branch has reached its cost limit.
- **SC-006**: Comparing three models yields three branches with byte-identical narration, and their
  cost, tokens, time, gate results and rating are visible on one screen.
- **SC-007**: The user can find the most expensive and the slowest step of any run within 1 minute.
- **SC-008**: While jobs run, controls respond within 1 second and status changes appear within 5
  seconds.
- **SC-009**: The web UI and notebook report identical values for every metric of the same run.

## Assumptions

**Scope**

- Out of scope: integration with the publishing product, user accounts, cloud deployment, landscape
  video, languages other than English and additional themes. The design must allow more themes.
- One theme, the Manim-style theme, ships first.
- Revising a delivered video inside the same branch is out of scope; the user starts a new branch or
  run. Changing an approved plan before delivery creates a new version.
- Runs and their media are kept until the user removes them outside the tool.

**Defaults (all configurable unless stated)**

- Per branch: US$5 cost, 40 agent turns, 30 minutes of working time, 2 review fix rounds and 3 gate
  retries before the one fresh attempt.
- The time limit counts time spent working, not time waiting for the user.
- Active time is total time minus time waiting for the user.
- For enforcing the cost limit only, a call with unknown usage counts at its highest possible price.
  Its recorded cost stays unknown.
- One repetition by default; the tool warns that fewer than 3 is a weak basis for ranking.
- One fixed reviewer model, held constant within a comparison.
- Costs are shown in US dollars; a charge in another currency is converted at a recorded rate, and is
  unknown in dollars if no rate is set.
- Transcript tolerance: at most 10% of words differ, and every number matches.
- Video: 1080x1920, 30 frames per second, H.264 with AAC audio, yuv420p, limited-range BT.709,
  duration within 0.15 seconds of the narration, loudness -14 ±1.5 LUFS, peak below -1 dB.
- Articles up to 50,000 characters are accepted.

**Dependencies**

- The user supplies API keys and accepts provider charges for live runs.
- Live research needs one search service, chosen during planning, with its own key and price.
- The existing rendering engine and theme are copied into this project during implementation; the
  project must not depend on files that are not version controlled.
- Capabilities and prices of each provider are confirmed when its registry entry is written.

**Constraints from the request, for planning**

- The workflow is a LangGraph graph with two human pauses, plus one after research when research is
  on.
- The scene writer writes React scene code.
- The tool starts with `docker compose up` and a filled `.env`.
- Sarvam word timings come from speech-to-text alignment; ElevenLabs timings come from its timing
  endpoint.
