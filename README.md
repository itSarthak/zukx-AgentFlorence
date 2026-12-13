# AgentFlorence

A local research tool that turns an article into a 20-30 second narrated vertical video, and compares
models and voices on quality, cost, tokens and time.

## Architecture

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

Paste an article and start. Pick an angle, edit and approve the script, then watch the video and rate
it. Every step shows its time, cost and tokens; a figure the provider did not report reads "unknown".

## Notebook

Open `01_run_and_compare.ipynb` from the Jupyter address (token from `.env`). It does the same things
with the same commands, on the same runs.

## Tests

```bash
make setup        # once: dependencies and git hooks
make test         # unit, contract and integration tests; sockets blocked, no keys
make lint         # ruff, mypy, import rules, UI and renderer checks
make e2e-mock     # a mock article to a real MP4
make e2e-parity   # the notebook and web clients see identical figures
make e2e-gates    # the real gates block a bad scene and the fixed one is delivered
make isolation    # starts the stack; the renderer reaches no network, database or secret
```

`make test` starts a throwaway Postgres container on 127.0.0.1:55432.

## Live checks
