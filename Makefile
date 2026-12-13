PG_IMAGE := postgres:17@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9
TEST_PG := agentflorence-testdb
export TEST_DATABASE_URL ?= postgresql+psycopg://agentflorence:agentflorence@127.0.0.1:55432/agentflorence

.PHONY: setup testdb testdb-stop test test-py test-renderer test-ui lint up down e2e-mock e2e-parity e2e-gates e2e-limits e2e-recovery isolation live-smoke

setup:
	uv sync
	npm ci --prefix renderer
	npm ci --prefix ui
	git config core.hooksPath .githooks
	uv run pre-commit install-hooks

# A throwaway Postgres on loopback; integration tests create and drop databases inside it.
testdb:
	@docker inspect $(TEST_PG) >/dev/null 2>&1 || docker run -d --name $(TEST_PG) \
		-e POSTGRES_USER=agentflorence -e POSTGRES_PASSWORD=agentflorence \
		-p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data $(PG_IMAGE) >/dev/null
	@docker start $(TEST_PG) >/dev/null
	@for i in $$(seq 1 60); do docker exec $(TEST_PG) pg_isready -h 127.0.0.1 -U agentflorence >/dev/null 2>&1 && exit 0; sleep 0.5; done; echo "test database did not start"; exit 1

testdb-stop:
	-docker rm -f $(TEST_PG)

test: test-py test-renderer test-ui

test-py: testdb
	uv run pytest

test-renderer:
	npm test --prefix renderer

test-ui:
	npm test --prefix ui

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run lint-imports
	npm run lint --prefix renderer
	npm run typecheck --prefix ui
	npm run lint --prefix ui

up:
	docker compose up --build -d

down:
	docker compose down

# A mock article to a real MP4 through the real renderer. No keys, no spend.
e2e-mock: testdb
	uv run pytest tests/integration/test_e2e_mock.py -m e2e

e2e-parity: testdb
	uv run pytest tests/integration/test_e2e_parity.py -m "e2e or integration"

e2e-gates: testdb
	uv run pytest tests/integration/test_e2e_gates.py -m e2e

e2e-limits: testdb
	uv run pytest tests/integration/test_e2e_limits.py -m e2e

e2e-recovery: testdb
	uv run pytest tests/integration/test_e2e_recovery.py -m e2e

# Builds and starts the whole stack, then probes the renderer container from inside.
isolation:
	docker compose up --build -d --wait
	uv run pytest tests/integration/test_isolation.py -m isolation

# Preview quotes locally. The live test unlocks sockets only after explicit confirmation.
PROVIDER ?= anthropic
LIVE_PYTEST ?= uv run --no-sync pytest

live-smoke:
	@SMOKE_PROVIDER="$(PROVIDER)" SMOKE_MODEL="$(MODEL)" CONFIRM="$(CONFIRM)" \
		$(LIVE_PYTEST) -s -rs -m live tests/live/test_smoke.py
