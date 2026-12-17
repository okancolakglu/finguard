.DEFAULT_GOAL := help
# `python -m <tool>` instead of the tool's console script: uv's unsigned launcher .exe
# files can be blocked by Windows Smart App Control; the signed python.exe is not.
RUN := uv run --frozen python -m

.PHONY: help install lint format typecheck audit test test-unit test-integration test-services \
        check migrations-check up down logs migrate revision loadtest demo explain seed \
        web-install web-check web-gen-api e2e

help: ## Show available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-18s %s\n", $$1, $$2}'

install: ## Install all dependencies (incl. dev)
	uv sync --frozen

lint: ## Lint and check formatting
	$(RUN) ruff check .
	$(RUN) ruff format --check .

format: ## Auto-format and auto-fix lint issues
	$(RUN) ruff format .
	$(RUN) ruff check --fix .

typecheck: ## mypy --strict
	$(RUN) mypy

audit: ## Dependency vulnerabilities (pip-audit) and static security analysis (bandit)
	uv export --frozen --all-groups --no-emit-project --quiet -o .audit-requirements.txt
	$(RUN) pip_audit --strict --disable-pip --require-hashes -r .audit-requirements.txt
	$(RUN) bandit --quiet --recursive app scripts

test-unit: ## Unit tests only (no infrastructure needed)
	$(RUN) pytest -m "not integration"

test-services: ## Start throwaway Postgres + Redis for integration tests
	docker compose -f docker-compose.test.yml up -d --wait

test-integration: test-services ## Integration tests against real Postgres + Redis
	$(RUN) pytest -m integration

test: test-services ## Full test suite with coverage
	$(RUN) pytest --cov

migrations-check: test-services ## Models and migrations agree (alembic check on the test database)
	set -a && . ./.env.test && set +a && $(RUN) alembic upgrade head && $(RUN) alembic check

check: lint typecheck audit migrations-check test ## Everything CI runs (except the Docker smoke test)

up: ## Build and start the stack (waits for health checks)
	docker compose up --build -d --wait

down: ## Stop the stack
	docker compose down
	docker compose -f docker-compose.test.yml down

logs: ## Tail API logs
	docker compose logs -f api

migrate: ## Apply migrations
	docker compose run --rm migrate

loadtest: ## k6 load test against the compose stack (relaxed limits; results in loadtest/results)
	sh loadtest/run.sh

demo: ## Scripted walkthrough: transfers, replay, fraud review, rate limit, reconciliation
	sh scripts/demo.sh

seed: ## Local-only demo users, accounts and transfers for the web UI (re-runnable)
	docker compose --profile seed run --rm seed

web-install: ## Install the web UI's dependencies (npm ci)
	cd web && npm ci

web-check: ## Web UI: lint, type check, unit tests and production build
	cd web && npm run lint && npm run typecheck && npm test && npm run build

web-gen-api: ## Regenerate the web UI's API types from the running API's /openapi.json
	cd web && npm run gen:api

e2e: ## Browser end-to-end tests against the compose stack started with docker-compose.e2e.yml
	cd web && npx playwright test

explain: ## EXPLAIN (ANALYZE, BUFFERS) of the hot queries against the compose database
	docker compose run --rm --no-deps -v "$(CURDIR)/scripts:/srv/scripts:ro" api \
		python -m scripts.explain_queries

revision: ## Autogenerate a migration: make revision m="add accounts"
	$(RUN) alembic revision --autogenerate -m "$(m)"
