# Quickstart: validating AgentFlorence

The commands below are the interface the implementation must provide. They do not work until the
phases in [plan.md](plan.md) are built.

## Prerequisites

Git, Docker with Compose (at least 8 GB for the VM), make, and uv for running tests on the host.

## Start in mock mode

```bash
cp .env.example .env        # leave keys empty; PROVIDER_MODE=mock
docker compose up --build
```

| Service | Address |
|---|---|
| Web UI and API | http://127.0.0.1:8000 |
| Notebook (token from `.env`) | http://127.0.0.1:8888 |
| Trace viewer | http://127.0.0.1:5500 |

## Scenarios

Each is run from the web UI; scenario 6 repeats it from `notebooks/01_run_and_compare.ipynb`.
Commands and bodies: [contracts/api.md](contracts/api.md).

| # | Do | Expect | Automated |
|---|---|---|---|
| 1 | Paste an article, pick an angle, approve, rate | A 20-30 s MP4; history row with per-step metrics; no spend | `make e2e-mock` |
| 2 | Select three fake models in scene-writer mode | Three branches, one audio hash, side-by-side view | `make e2e-compare` |
| 3 | `docker compose kill worker` during production, then `docker compose up -d worker` | Run resumes; no finished paid call repeats | `make e2e-recovery` |
| 4 | Choose the fake writer "overflow" | Layout gate fails with the frame; writer gets the reason | `make e2e-gates` |
| 5 | Set a cost limit below the priced fake's next call | Branch stops and names the cost limit | `make e2e-limits` |
| 6 | Start in the notebook, approve in the web UI, inspect in the notebook | Same run and same figures | `make e2e-parity` |

With research on, scenario 1 has one extra pause after the angle: accept one addition, reject one,
and check that only the accepted one is in the plan.

## Tests and checks

```bash
make test       # unit, contract and integration; sockets blocked, no keys
make lint       # ruff, mypy, import rules, UI and renderer checks
make isolation  # renderer cannot reach the network, postgres or any secret
```

## Live checks (spend money)

```bash
make live-smoke PROVIDER=anthropic              # prints the expected cost and stops
make live-smoke PROVIDER=anthropic CONFIRM=1    # runs it
```

Never part of `make test`. Set `PROVIDER_MODE=live` and only the keys you intend to use. Prices and
the rupee rate are in `config/prices.yaml` and `.env`
([contracts/config-files.md](contracts/config-files.md)).
