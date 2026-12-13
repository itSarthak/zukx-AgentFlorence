# Contract: HTTP API, Python client and notebook

One command set serves the web UI and the notebook. The web form is generated from the
`RunConfig` JSON schema; the notebook constructs the same Pydantic model.

## Endpoints

| Method and path | Client method | Purpose |
|---|---|---|
| `GET /api/config/schema` | `config_schema()` | `RunConfig` schema plus which controls each model and voice supports, with reasons for disabled ones |
| `GET /api/models`, `GET /api/themes` | `models()`, `themes()` | Registry and theme list with readiness flags |
| `POST /api/preflight` | `preflight(config)` | Rejections and degradations before anything is spent |
| `POST /api/runs` | `start(article, config)` | Store the article and queue the run |
| `GET /api/runs`, `GET /api/runs/{id}` | `runs()`, `inspect(id)` | History rows; run with branches, pauses and totals |
| `GET /api/runs/{id}/trace` | `trace(id)` | Attempts, calls, usage, gates, findings, artifact links |
| `GET /api/artifacts/{hash}` | `artifact(hash)` | Media and text, with `nosniff`; generated source is download-only |
| `POST /api/pauses/{id}/decision` | `pick()`, `decide_research()`, `approve()` | Resolve one pause |
| `POST /api/branches/{id}/cancel` \| `/resume` | `cancel()`, `resume()` | Control a branch |
| `POST /api/calls/{id}/retry` | `authorize_retry()` | Allow a new attempt after an unknown outcome |
| `PUT /api/branches/{id}/rating` | `rate()` | Rating 1-5 and note |
| `GET /api/compare?branch=…` | `compare(ids)` | 2-4 runs or branches |
| `GET /api/runs/{id}/export.json` | `export_run(id)` | Full run record without secrets |
| `GET /api/history.csv` | `export_history()` | History; cells starting with `= + - @` are escaped |
| `GET /api/events` | `wait_for(id, status)` | Server-sent events, resumable with `Last-Event-ID` |

## Decision body

`{ "input_hash": "...", "decision": "...", "edits": {...} }`. The server applies it only if the
pause is open and `input_hash` matches; otherwise `409`. The same request repeated returns the first
result.

- Angle: chosen index or edited text.
- Research: accept or reject per addition.
- Approval: edited plan, theme, voice settings. A changed plan creates a new version.

## Errors

`{ "code": "...", "message": "...", "correlation_id": "..." }`. No secret or raw provider payload
appears in a response.

## Protection of the local API

No accounts. Published ports bind to `127.0.0.1`. Every request needs a `Host` from a fixed list
(`localhost:8000`, `127.0.0.1:8000`, `api:8000`). Every change also needs
`Content-Type: application/json`, the header `X-AgentFlorence-Client`, and an `Origin` that is
same-origin or absent. CORS is not enabled. This stops another web page from starting paid runs.
