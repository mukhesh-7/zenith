SHELL := /bin/bash
.DEFAULT_GOAL := help
.PHONY: help env install hooks fmt lint typecheck contracts check-env check-license \
        check test test-unit test-integration test-cov image image-standalone \
        run up run-local down logs ps migrate migrate-status revision diagnose \
        health smoke clean nuke

COMPOSE     := docker compose -f docker/docker-compose.yml --env-file .env
DEV_COMPOSE := docker compose -f docker/docker-compose.yml -f docker/docker-compose.override.yml --env-file .env
UV          := uv
VERSION     := $(shell grep -m1 '^version' pyproject.toml | cut -d'"' -f2)

# Host-side ports for `make run`. Override when another stack already holds one,
# e.g. `make run CONSOLE_PORT=9101`.
API_PORT     ?= 8000
CONSOLE_PORT ?= 9001

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ── Setup ────────────────────────────────────────────────────────────────────
env: ## Create .env from .env.example (never overwrites)
	@if [ -f .env ]; then \
	  echo ".env already exists — leaving it alone."; \
	else \
	  cp .env.example .env && echo "Created .env from .env.example."; \
	fi

install: ## Install the locked dependency set
	$(UV) sync --all-groups

hooks: install ## Install pre-commit hooks
	$(UV) run pre-commit install

# ── Quality gates ────────────────────────────────────────────────────────────
fmt: ## Format
	$(UV) run ruff format src tests scripts
	$(UV) run ruff check --fix src tests scripts

lint: ## Lint, no fixes
	$(UV) run ruff format --check src tests scripts
	$(UV) run ruff check src tests scripts

typecheck: ## mypy --strict
	$(UV) run mypy

contracts: ## Import contracts
	$(UV) run lint-imports --config .importlinter

check-env: ## .env.example covers every setting the code reads
	$(UV) run python scripts/check_env.py

check-license: ## LICENSE and pyproject agree
	$(UV) run python scripts/check_license.py

check: lint typecheck contracts check-env check-license test-unit ## Everything CI runs, minus containers

# ── Tests ────────────────────────────────────────────────────────────────────
test: ## Every tier available on this machine
	$(UV) run pytest

test-unit: ## Unit + API only, no Docker needed
	$(UV) run pytest -m "not integration"

test-integration: ## Against real Postgres/Redis/MinIO
	$(UV) run pytest -m integration

test-cov: ## Coverage report
	$(UV) run pytest --cov --cov-report=term-missing --cov-report=html

# ── Images ───────────────────────────────────────────────────────────────────
image: ## Build the application image
	docker build -f docker/Dockerfile -t zenith:$(VERSION) -t zenith:latest .

image-standalone: ## Build the self-contained image (bundles Postgres, Redis, MinIO)
	docker build -f docker/Dockerfile.standalone \
	  -t zenith:$(VERSION)-standalone -t zenith:standalone .

# ── Running ──────────────────────────────────────────────────────────────────
run: image-standalone ## One container, nothing else needed: http://localhost:$(API_PORT)
	docker run --rm -it -p $(API_PORT):8000 -p $(CONSOLE_PORT):9001 \
	  -v zenith-data:/var/lib/zenith --name zenith zenith:standalone

up: env ## Full stack: data services plus the application
	$(DEV_COMPOSE) --profile core --profile dev up -d --build
	@$(MAKE) --no-print-directory health

run-local: env ## Run on the host against the stack's data services
	$(DEV_COMPOSE) --profile core up -d postgres redis minio
	@ZENITH_DB_DSN=postgresql+asyncpg://zenith:zenith@localhost:5432/zenith \
	 ZENITH_REDIS_URL=redis://localhost:6379/0 \
	 ZENITH_S3_ENDPOINT=http://localhost:9000 \
	 $(UV) run python -m zenith migrate upgrade head
	@ZENITH_DB_DSN=postgresql+asyncpg://zenith:zenith@localhost:5432/zenith \
	 ZENITH_REDIS_URL=redis://localhost:6379/0 \
	 ZENITH_S3_ENDPOINT=http://localhost:9000 \
	 ZENITH_LOG_FORMAT=console \
	 $(UV) run python -m zenith serve

down: ## Stop, keep volumes
	$(COMPOSE) --profile "*" down --remove-orphans

logs: ## Tail logs
	$(COMPOSE) --profile "*" logs -f --tail=100

ps: ## Show the stack
	$(COMPOSE) --profile "*" ps

# ── Migrations ───────────────────────────────────────────────────────────────
migrate: ## Apply migrations
	$(COMPOSE) run --rm migrator

migrate-status: ## Show the applied revision
	$(COMPOSE) run --rm --no-deps migrator migrate current

revision: ## make revision m="what it does"
	@test -n "$(m)" || (echo "usage: make revision m=\"what it does\"" && exit 1)
	$(UV) run alembic revision -m "$(m)"

# ── Verification ─────────────────────────────────────────────────────────────
diagnose: ## Configuration and dependency status
	$(COMPOSE) run --rm --no-deps zenith admin diagnose

health: ## Wait for containers to report healthy
	@bash scripts/wait_for_health.sh

smoke: ## Assert a running stack
	@bash scripts/smoke.sh

# ── Cleanup ──────────────────────────────────────────────────────────────────
clean: ## Remove caches and build artefacts
	rm -rf .ruff_cache .mypy_cache .pytest_cache htmlcov .coverage dist build
	find . -type d -name __pycache__ -not -path "./.venv/*" -exec rm -rf {} + 2>/dev/null || true

nuke: ## Stop and DELETE volumes
	$(COMPOSE) --profile "*" down -v --remove-orphans
