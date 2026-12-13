# Data Model

Postgres is the source of truth. LangGraph checkpoint tables are owned by the checkpointer and are
never read for accounting. Money is `numeric`, never floating point. Times are UTC.

"Run" in the spec is the `experiment` table.

## Changes to the proposed schema

| Change | Why |
|---|---|
| `branch.kind` = `shared` or `branch`; shared steps get their own row | Limits, status, stop reason and attempts work the same way for both (FR-038) |
| `call.call_key` unique, with request and response hashes | Replay after a restart returns the stored result instead of paying again (FR-040) |
| New `call_usage` lines | One call can be billed on more than one model (server-side fallback) |
| New `pause`, `plan_version`, `narration`, `research_addition` | Pauses, versions and freezing need their own records (FR-003, FR-008) |
| New `gate_result`, `review_finding`, `video` | Gate evidence and reviewer opinions are shown with results (FR-017) |
| New `readiness` | The API can check for keys it never receives |

## Tables

### experiment
`id`, `article_hash`, `title`, `mode` (`single`, `scene_writer`, `end_to_end`), `run_config` jsonb,
`provenance` jsonb (model ids, parameters, prompt versions, theme version, engine and renderer
digests, price-list version), `shared_manifest_hash` null, `created_at`.

### branch
`id`, `experiment_id`, `kind`, `model_config` jsonb, `repetition`, `run_order`, `thread_id` unique,
`status`, `limits` jsonb, `stop_reason` null, `turns_used`, `spent_usd`, `reserved_usd`,
`working_ms`, `assistance` jsonb, `rating` null (1-5), `rating_note`.
Unique: (`experiment_id`, `kind`, `model_config`, `repetition`).

### attempt
`id`, `branch_id`, `step`, `ordinal`, `status`, `error` jsonb, `correlation_id`, `queued_at`,
`started_at`, `ended_at`.

### call
`id`, `attempt_id`, `branch_id`, `call_key` unique, `kind` (`llm`, `tool`, `tts`, `stt`, `search`,
`render`), `provider`, `requested_model`, `served_model` null, `provider_request_id` null,
`status`, `intent_at`, `ended_at` null, `request_hash`, `response_hash` null, `reserved_usd`,
`latency_ms` null.

`call_key` = branch + step + input version + logical attempt + turn + operation index. It is fixed
before the request is sent. Two repetitions with identical prompts have different keys.

### call_usage
`call_id`, `ordinal`, `model`, `input_tokens`, `cache_read_tokens`, `cache_write_tokens`,
`output_tokens`, `reasoning_tokens`, `characters`, `audio_seconds`, `searches`, `raw` jsonb,
`cost_native`, `currency`, `cost_usd`, `fx_rate`, `price_version`. Every quantity and cost is
nullable: null means unknown.

### artifact and attempt_artifact
`artifact(hash pk, media_type, uri, bytes, created_at)`, immutable, SHA-256 of the content.
`attempt_artifact(attempt_id, artifact_hash, role)`.

### pause and approval
`pause(id, branch_id, kind[angle|research|approval], checkpoint_id, input_hash, status, reason null,
created_at, resolved_at null)`.
`approval(id, experiment_id, branch_id, pause_id, checkpoint_id, artifact_hash, decision,
edit_hash null, client[web|notebook], decided_at)`. A pause accepts exactly one decision.

### plan_version, narration, research_addition
`plan_version(id, branch_id, version, artifact_hash, parent_hash null, author[model|user])`.
`narration(id, branch_id, version, plan_version_id, audio_hash, raw_audio_hash, timings_hash,
voice jsonb, duration_s, status[candidate|frozen|rejected])`.
`research_addition(id, branch_id, claim, source_url not null, snippet, decision[pending|accepted|
rejected])`.

A scene-writer branch points to the shared branch's frozen `narration`; it is not copied.

### gate_result, review_finding, video
`gate_result(id, attempt_id, gate, policy_version, passed, detail jsonb, artifact_hash)`.
`review_finding(id, attempt_id, round, severity, text, frame null, resolved)`.
`video(id, branch_id, artifact_hash, narration_id, created_at)`.

### job, price, readiness
`job(id, experiment_id, branch_id, status, lease_owner, lease_expires_at, heartbeat_at, fence_token,
attempts)`, at most one active job per branch.
`price(version, provider, model, unit, amount, currency, effective_from, effective_to, window jsonb)`.
`readiness(registry_digest, present jsonb of booleans, updated_at)`. Never holds key values.

## Token normalisation

| Field | Meaning |
|---|---|
| `input_tokens` | Input not read from or written to cache |
| `cache_read_tokens`, `cache_write_tokens` | Cached input, disjoint from `input_tokens` |
| `output_tokens` | All billed output, including reasoning |
| `reasoning_tokens` | Subset of `output_tokens` |
| total (derived) | input + cache read + cache write + output; unknown if any part is unknown |

The history column "input" shows input + cache read + cache write. Each adapter maps its provider's
fields to these definitions and keeps the raw values in `raw`.

A total over several calls shows the sum of the known parts and an `incomplete` flag when any part is
unknown.

## State transitions

**branch**: `queued → running → waiting → queued … → delivered`. From `running` it can also reach
`failed`, `stopped_limit`, `blocked_unknown_call` or `cancelled`. `blocked_unknown_call` returns to
`queued` only after the user authorises a new attempt.

**call**: `intended → succeeded | failed | unknown`. A call found `intended` after a restart becomes
`unknown`. An `unknown` call is never re-sent; an authorised retry is a new row with a new key.

**narration**: `candidate → frozen` after the duration and transcript gates pass, else `rejected`,
which reopens the approval pause with the reason.

## Validation rules

- Article: 1 to 50,000 characters, stored byte-for-byte.
- Angles: 2 or 3.
- Plan: each line has text, diagram change, appears, leaves, carries over, colour roles and readout.
  A word count outside 65-100 warns at approval; the duration gate decides.
- Research addition without a source URL is discarded before it is shown.
- Rating 1-5; only for a delivered branch.
- A model entry without a price for the call date cannot be dispatched.

## Times

- **Working time**: sum of attempt durations. Excludes pauses and queue waits. The limit uses it.
- **Active time**: run elapsed time minus time waiting for the user. Includes queue waits.
- Queue wait, provider time, render wait and render time are recorded separately.
