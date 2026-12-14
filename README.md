# AgentFlorence

A local research tool that turns an article into a 20-30 second narrated vertical video, and compares
models and voices on quality, cost, tokens and time.

## Architecture

The web UI and notebook use the same FastAPI commands. The worker claims jobs from Postgres and
advances a LangGraph thread with Postgres checkpoints. The call journal records each request before
dispatch and supplies completed responses during replay. The isolated renderer generates frames and
video. Content-addressed artifacts hold the inputs and outputs.

## Prerequisites

Git, make, Docker with Compose (give the VM at least 8 GB). To run tests on the host you also need
[uv](https://docs.astral.sh/uv/), Node 22 or later and ffmpeg.

## `.env`

```bash
cp .env.example .env
```

For mock mode leave every `*_API_KEY` empty, keep `PROVIDER_MODE=mock`, and set
`POSTGRES_PASSWORD` and `JUPYTER_TOKEN` to any values.

## Start

```bash
docker compose up --build
```

Mock mode needs no keys and spends nothing. Services listen on this machine only:
web UI and API on http://127.0.0.1:8000, notebook on http://127.0.0.1:8888, trace viewer on
http://127.0.0.1:5500.

## Web UI

**History** lists every run with its cost, tokens, total and active time and ratings; click a row for
the trace of every step and call, with inputs, outputs and media. Export the history as CSV or one run
as JSON. A copy of the timings also goes to the trace viewer on http://127.0.0.1:5500; the database
remains the record.

Paste an article and press **Start from the first step**. Pick an angle, edit and approve the script,
then watch the video and rate it. Every step shows its time, cost and tokens; a figure the provider
did not report reads "unknown".

The run screen draws the workflow graph. A step is blue while it runs, yellow while it waits for you,
green once done and red if it failed. **Activity** lists each model call, tool call, voice,
transcription and render as it happens, with what it produced; **Show full input** fetches what was
sent. Updates arrive per call, not word by word.

Select a step in the graph to filter the activity to it, then:

- **Play from here** replays the recorded run from that step. Nothing is called and nothing is spent.
- **Re-run from this step** makes a new branch that reuses the earlier work from the LangGraph
  checkpoint and calls the models again from that step on. A pause you re-run asks you again. The
  original branch is kept, and in live mode the new calls cost money, up to the same limits.

Before starting, set the maximum cost, model turns and working minutes. Time waiting for a decision
or a worker is excluded from working time. The run shows which limit stopped a branch.

Cancel suspends a queued, running or waiting branch. Resume continues a cancelled or failed branch
from its checkpoint; after a failure, the call that failed is sent again and completed calls are not. An in-flight request may finish after cancellation, and its outcome is still
recorded. A restarted worker reclaims an abandoned job after its lease expires (within 30 seconds
of the last heartbeat). If the outcome of a paid request is unknown, **Authorize retry** permits a
new attempt under the same limits. The original request may have been billed.

## Notebook

Open `01_run_and_compare.ipynb` from the Jupyter address (token from `.env`). It does the same things
with the same commands, on the same runs. Set limits in the configuration cell. Use the final
control cells to inspect the stop reason, cancel, resume or authorize a retry.

## Tests

```bash
make setup        # once: dependencies and git hooks
make test         # unit, contract and integration tests; sockets blocked, no keys
make lint         # ruff, mypy, import rules, UI and renderer checks
make e2e-mock     # a mock article to a real MP4
make e2e-parity   # the notebook and web clients see identical figures
make e2e-gates    # the real gates block a bad scene and the fixed one is delivered
make e2e-limits   # a priced stand-in is blocked before dispatch
make e2e-recovery # restart during production and replay the finished journaled call
make isolation    # starts the stack; the renderer reaches no network, database or secret
```

`make test` starts a throwaway Postgres container on 127.0.0.1:55432.

## Live checks

Set `PROVIDER_MODE=live` and provide `ANTHROPIC_API_KEY` for the fixed vision reviewer
(`claude-sonnet-5-5`). Add `GEMINI_API_KEY` or `DEEPSEEK_API_KEY` to select those writers.
An OpenAI-compatible endpoint needs a model entry with its URL, capabilities, key variable name
and price reference in `config/models.yaml`, plus an active price in `config/prices.yaml`.
Compose passes `OPENAI_COMPAT_API_KEY` to the worker by default. For a custom key variable, pass
it through the worker's environment in a local Compose override.

Set `SARVAM_API_KEY` and a positive `INR_PER_USD` for Sarvam. For ElevenLabs, set
`ELEVENLABS_API_KEY` and choose a voice ID from your ElevenLabs account. The UI and notebook
show the supported controls for the selected model and voice. Preflight checks recent worker key
presence, the reviewer, prices and currency conversion before queuing. Provider keys go to the
worker only. The API receives presence flags. The Compose stack runs one worker. If you run
worker replicas, give them the same provider configuration.

Live narration uses the processed audio for the duration and transcript checks. The original
audio, processed audio and script-aligned timings are retained. With the default tempo and padding,
the transcript supplies the timings and the run records when synthesis timings were discarded.

Preview a smoke check to see the quote without making a request.

```bash
make live-smoke PROVIDER=anthropic
make live-smoke PROVIDER=anthropic MODEL=claude-sonnet-5-5 CONFIRM=1
```

When Google answers with an error such as 503 or 429 it does not bill the request, so the app retries
it by itself for about two minutes, without using a model turn. A used-up daily quota is not retried.\nA scene writer that asks for nothing new in four replies in a row is stopped, so it cannot spend all\nof the run's model turns going round in circles. Other failures that might have been
billed stop the run and wait for you to authorise the retry.

A provider probe reads its key from the shell that launches it, not from `.env` by itself. Load
the file first with `set -a; . ./.env; set +a`. Use `PROVIDER=sarvam` or
`PROVIDER=elevenlabs` for synthesis and transcription. Set `SMOKE_VOICE_ID` for ElevenLabs.
Confirmed smoke checks spend money and are excluded from `make test`.
