.DEFAULT_GOAL := help
# `python -m <tool>` instead of the tool's console script: uv's unsigned launcher .exe
# files can be blocked by Windows Smart App Control; the signed python.exe is not.
RUN := uv run --frozen python -m

.PHONY: help install lint format typecheck test test-unit test-integration test-services \
        check up down logs migrate revision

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

test-unit: ## Unit tests only (no infrastructure needed)
	$(RUN) pytest -m "not integration"

test-services: ## Start throwaway Postgres + Redis for integration tests
	docker compose -f docker-compose.test.yml up -d --wait

test-integration: test-services ## Integration tests against real Postgres + Redis
	$(RUN) pytest -m integration

test: test-services ## Full test suite with coverage
	$(RUN) pytest --cov

check: lint typecheck test ## Everything CI runs

up: ## Build and start the stack (waits for health checks)
	docker compose up --build -d --wait

down: ## Stop the stack
	docker compose down
	docker compose -f docker-compose.test.yml down

logs: ## Tail API logs
	docker compose logs -f api

migrate: ## Apply migrations
	docker compose run --rm migrate

revision: ## Autogenerate a migration: make revision m="add accounts"
	$(RUN) alembic revision --autogenerate -m "$(m)"
