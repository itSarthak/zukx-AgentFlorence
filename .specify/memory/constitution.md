<!--
Sync Impact Report
Version change: none → 1.0.0 (initial ratification)
Modified principles: none
Added principles:
  - I. Test-Driven Development (NON-NEGOTIABLE)
  - II. Modularity and Code Quality
  - III. Reproducibility and Fair Comparison
  - IV. Observability and Accounting
  - V. Security
  - VI. Spend Control
  - VII. Git Hygiene
  - VIII. Documentation
Added sections: Governance
Removed sections: the two unnamed template slots (all rules fit under the principles)
Scope: AgentFlorence only. The parent workspace constitution (Project Zukx) is unchanged and does
  not govern this project.
Templates:
  ✅ updated .specify/templates/plan-template.md
  ✅ updated .specify/templates/spec-template.md
  ✅ updated .specify/templates/tasks-template.md
  ✅ no change needed .specify/templates/checklist-template.md
  ✅ no change needed .specify/templates/constitution-template.md
Command guidance: ✅ installed speckit commands need no change
Follow-up TODOs, all due during implementation:
  - Initialize the Git repository.
  - Write README.md (VIII).
  - Add the pre-commit checks and commit-msg hook (II, VII).
  - docs/agentflorence-decisions.html credits coding agents used for design help. They are not
    models AgentFlorence runs, but Principle VII still bars that credit from committed files.
-->

# AgentFlorence Constitution

AgentFlorence is a local research tool that runs one article-to-video agent workflow across
several LLM and text-to-speech providers, then compares quality, cost, tokens and latency.

Every rule below is mandatory.

## Core Principles

### I. Test-Driven Development (NON-NEGOTIABLE)

- Developers MUST write a unit or integration test first, watch it fail for the expected reason,
  implement the smallest change that passes, then refactor.
  *Rationale: a test never seen failing does not prove it can detect the defect.*
- Tests MUST NOT call paid or external APIs; LLM and audio providers MUST be replaced by
  deterministic fakes and recorded fixtures.
  *Rationale: the suite has to be free, repeatable and runnable offline.*
- Every provider adapter MUST pass one shared contract test suite.
  *Rationale: providers can only be compared if they behave the same way behind the interface.*
- Every automated video gate MUST have a passing fixture and a deliberately failing fixture.
  *Rationale: a gate that has never rejected anything is not known to work.*
- Live provider checks MUST be separate from the test suite, opt-in, marked, and MUST state their
  expected cost before running.
  *Rationale: money is spent only when someone knowingly chooses to spend it.*

### II. Modularity and Code Quality

- Python code MUST live under `src/` in separate packages: `core` (domain types), `agents`,
  `workflow`, `providers`, `audio`, `observability`, `storage` and `api`. Notebooks MUST live in
  `notebooks/`, the web UI in `ui/` and the Node renderer in `renderer/`.
  *Rationale: a fixed layout gives every responsibility one obvious home.*
- `core` MUST NOT import any other project package. `providers` and `audio` MUST NOT import
  `workflow` or `api`. Only `providers` may import LLM vendor SDKs, and only `audio` may import
  TTS SDKs.
  *Rationale: one-way dependencies let a provider be added or swapped without touching the rest.*
- Public functions and classes MUST have type hints, and type checking and lint MUST run in
  pre-commit.
  *Rationale: interface mistakes are caught before they enter history.*
- Docstrings and comments MUST explain why a decision was made, not what the next line does.
  *Rationale: the code already shows what it does, but not the reason for it.*
- Notebooks MUST contain only configuration, calls and display: no business logic, no provider
  SDK imports, and no function longer than a few lines.
  *Rationale: logic in a notebook escapes tests and drifts from the web UI.*
- The web UI and notebook MUST use the same API commands and the same `RunConfig` schema. A
  feature is not done until both can use it.
  *Rationale: a run means the same thing however it was started.*

### III. Reproducibility and Fair Comparison

- Every step MUST write immutable, content-hashed artifacts, and a run MUST be able to resume
  from any completed step.
  *Rationale: results stay traceable and finished paid work is not repeated.*
- The approved plan, audio bytes and word timings MUST be frozen. They MUST be regenerated only
  by an explicit action that creates a new version.
  *Rationale: what the owner approved must not change underneath a comparison.*
- Every run MUST record model ids, parameters, prompt versions, theme version, renderer version
  and price-list version.
  *Rationale: a result without its inputs cannot be reproduced or explained.*
- Comparisons MUST declare their mode (scene-writer or end-to-end) and MUST show human edits,
  reviewer assistance and retry budgets beside any score.
  *Rationale: unequal help or effort would otherwise read as model quality.*
- A ranking drawn from a single sample MUST say that it is.
  *Rationale: one output of a non-deterministic model is an anecdote, not evidence.*

### IV. Observability and Accounting

- Every LLM call, tool call, TTS/STT call and render MUST be a recorded span with status, start,
  end and latency.
  *Rationale: time and failures cannot be attributed to work that was never recorded.*
- Tokens (input, cached input, output, reasoning, total) and cost MUST be recorded per call and
  aggregated per step, branch and run, including failed attempts and retries.
  *Rationale: failures are billed too, so leaving them out understates the real cost.*
- Unknown usage or price MUST be stored as unknown, never as zero.
  *Rationale: a false zero makes a provider look cheaper than it is.*
- Postgres MUST be the source of truth. MLflow is only a trace viewer, and losing it MUST lose
  no accounting.
  *Rationale: comparisons must not depend on a replaceable viewing tool.*

### V. Security

- Article text and model output MUST be treated as untrusted data.
  *Rationale: either can carry instructions or code that the owner never intended to run.*
- Model-written code MUST be compiled and executed only in the renderer container, which MUST
  have no secrets, no external network, a non-root user, a read-only root filesystem, resource
  and time limits, no Docker socket and no host mounts.
  *Rationale: hostile or broken code must have nothing to steal and nowhere to go.*
- API keys MUST come only from environment variables. They MUST NOT be logged, traced, stored in
  the database or committed.
  *Rationale: every extra copy of a key is another way for it to leak.*
- Application errors MUST be logged with structured context and a correlation id, with sensitive
  values redacted.
  *Rationale: failures must be diagnosable without exposing secrets.*

### VI. Spend Control

- Every branch MUST have a maximum cost, a maximum number of agent turns and a maximum wall time.
  Reaching a limit MUST stop the branch and record why.
  *Rationale: an agent loop left unbounded can spend money and time indefinitely.*
- A paid external call MUST be recorded as intended before it is sent.
  *Rationale: after a crash, a call that may already have been billed is not silently repeated.*

### VII. Git Hygiene

- Each completed, verified milestone MUST be committed, using Conventional Commits, and each
  commit MUST be atomic.
  *Rationale: history stays reviewable and any change can be reverted on its own.*
- Commits MUST be authored solely under the project owner's configured git identity, with no
  `Co-Authored-By` trailers and no bot or assistant attribution in messages, files or metadata.
  A `commit-msg` hook MUST reject such trailers.
  *Rationale: authorship belongs to the owner alone, and a hook enforces it without vigilance.*
- `.env`, keys, generated media and database volumes MUST NOT be committed.
  *Rationale: secrets and bulky generated files are very hard to remove from history.*

### VIII. Documentation

- `README.md` MUST let a new person on a fresh machine understand the architecture, install
  prerequisites, fill in `.env`, start Docker Compose, run the web UI and the notebook, and run
  the tests.
  *Rationale: a tool only its author can run is not reproducible research.*

## Governance

- This constitution MUST override generic guidance, including Spec Kit defaults.
  *Rationale: project rules are worthless if a default can quietly outrank them.*
- Every plan MUST check these principles before design and again after it.
  *Rationale: design work can introduce violations that the first check could not see.*
- An exception MUST be recorded with its reason and approved by the owner.
  *Rationale: a deliberate departure must be distinguishable from an oversight.*
- An amendment MUST state the change and its reason, be approved by the owner, and update the
  affected templates and guidance.
  *Rationale: templates that lag the constitution reintroduce the old rules.*
- Versions MUST follow semantic versioning: MAJOR for removing or redefining a principle, MINOR
  for adding or materially expanding one, PATCH for clarifications.
  *Rationale: the version number signals whether existing plans need rechecking.*
- Each milestone review MUST verify the applicable principles before the milestone is committed.
  *Rationale: a violation is cheapest to fix before it enters history.*

**Version**: 1.0.0 | **Ratified**: 2026-12-13 | **Last Amended**: 2026-12-13
