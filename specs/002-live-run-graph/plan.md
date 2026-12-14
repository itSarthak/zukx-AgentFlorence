# Plan: live run graph, activity feed and replay

## What the owner gets

1. A start screen laid out as a bento grid, with one button that starts at the first step.
2. A run screen with the workflow drawn as a graph. Each step turns green as it finishes.
3. A live feed of what the agent generated and which tools it called, one entry per call.
4. **Playback**: watch a recorded branch again from any step. Nothing is called.
5. **Re-run from a step**: a new branch that reuses earlier work from the checkpoint and calls
   models again from that step on. The original branch is not changed.

Token-by-token streaming is out of scope (owner's choice): it would change every provider adapter.

## Design

- **One source for the shape**: `core/graph.py` names the steps and edges. `workflow/graph.py`
  builds LangGraph from them and `GET /api/graph` serves them, so the drawing cannot drift.
- **Step progress**: a `node_run` table, written by the worker around every node. Spans cover only
  the steps that do work, so they cannot show pauses. Branches recorded before this table get
  their earlier steps inferred from how far they reached.
- **Feed**: `GET /api/branches/{id}/live`, server-sent events. Each event is one item (step, call,
  gate or decision) with a stable id, sent again only when it changes. Call inputs can be large,
  so they are fetched on demand from `GET /api/calls/{id}`. The stream ends once no job has the
  branch, and the UI reopens it on the next status event.
- **Playback** is computed in the browser from the same items.
- **Re-run**: `POST /api/branches/{id}/rerun` creates a branch with `fork = {branch_id, step}` and
  queues it (the API never runs the workflow). The worker finds the source thread's checkpoint
  whose next node is that step, copies the rows that state refers to (plan versions, approval,
  narration) to the new branch, and seeds the new thread with `update_state`. The state written is
  stored with the copied rows, so a retry does not depend on the source. A pause being re-run is
  not copied, so the owner decides again. One reopened by a rejected take keeps the reason and the
  earlier approvals. The new branch gets the source's limits, and preflight runs again because it
  can spend money (not for `render`, which calls no model or voice).

## New endpoints

| Method and path | Client method | Purpose |
|---|---|---|
| `GET /api/graph` | `graph()` | The workflow's nodes and edges |
| `GET /api/branches/{id}/live` | `live(branch_id)` | Feed items; server-sent events, or all at once with `follow=false` |
| `GET /api/calls/{id}` | `call(call_id)` | One call with its input and output |
| `POST /api/branches/{id}/rerun` | `rerun(branch_id, from_step)` | New branch from that step's checkpoint |

## Constitution check

- I: tests first for each part; fakes only.
- II: shape in `core`; api still imports neither `workflow` nor `agents`; UI and notebook use the
  same new commands.
- III: every re-run is a new branch; video provenance records what it was forked from; reviewer
  assistance flags are carried over.
- IV, VI: new calls are journaled and limited as before; reused steps make no call rows.
- V: feed text is rendered as text, redacted, and without provider continuation state.

## Order of work

1. `core/graph.py`, migration `0004`, step recording.
2. Feed and call endpoints.
3. Re-run service and worker seeding.
4. UI: graph, feed, playback, re-run, bento start screen.
5. Client, notebook, README.
6. Full tests and lint, a browser run in mock mode, then an independent Codex review.
