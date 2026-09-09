SHELL := /bin/bash
.DEFAULT_GOAL := help
.PHONY: help env install hooks fmt lint typecheck contracts check-env check-license \
        check check-compose test test-unit test-integration test-cov image image-standalone \
        run up run-local down logs ps migrate migrate-status revision diagnose \
        console status watch config ping wait routes health smoke clean nuke

COMPOSE     := docker compose -f docker/docker-compose.yml --env-file .env
DEV_COMPOSE := docker compose -f docker/docker-compose.yml -f docker/docker-compose.override.yml --env-file .env
UV          := uv

# tests/ is kept on disk but not published (see .gitignore), so every target that
# touches it degrades gracefully when it is absent rather than failing a clean clone.
TEST_PATHS  := $(wildcard tests)
LINT_PATHS  := src scripts $(TEST_PATHS)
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
	$(UV) run ruff format $(LINT_PATHS)
	$(UV) run ruff check --fix $(LINT_PATHS)

lint: ## Lint, no fixes
	$(UV) run ruff format --check $(LINT_PATHS)
	$(UV) run ruff check $(LINT_PATHS)

typecheck: ## mypy --strict
	$(UV) run mypy src $(TEST_PATHS)

contracts: ## Import contracts
	$(UV) run lint-imports --config .importlinter

check-env: ## .env.example covers every setting the code reads
	$(UV) run python scripts/check_env.py

check-compose: ## Compose passes every setting the code reads
	$(UV) run python scripts/check_compose_env.py

check-license: ## LICENSE and pyproject agree
	$(UV) run python scripts/check_license.py

check: lint typecheck contracts check-env check-compose check-license test-unit ## Everything CI runs, minus containers

# ── Tests ────────────────────────────────────────────────────────────────────
test: ## Every tier available on this machine
	@test -d tests || { echo "No tests/ directory — skipping."; exit 0; }
	$(UV) run pytest

test-unit: ## Unit + API only, no Docker needed
	@test -d tests || { echo "No tests/ directory — skipping."; exit 0; }
	$(UV) run pytest -m "not integration"

test-integration: ## Against real Postgres/Redis/MinIO
	@test -d tests || { echo "No tests/ directory — skipping."; exit 0; }
	$(UV) run pytest -m integration

test-cov: ## Coverage report
	@test -d tests || { echo "No tests/ directory — skipping."; exit 0; }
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

# ── Operator ─────────────────────────────────────────────────────────────────
# Every one of these runs against the *stack*. To ask the same questions of a process
# running on the host, drop the `$(COMPOSE) run` and use `uv run python -m zenith`.
diagnose: ## Configuration and dependency status
	$(COMPOSE) run --rm --no-deps zenith admin diagnose

discover: ## Poll sources now and catalogue what is found (fetches the live network)
	$(COMPOSE) run --rm --no-deps zenith admin discover $(if $(source),$(source),) $(if $(limit),--limit $(limit),)

sources: ## Connector inventory and last-success state
	$(COMPOSE) run --rm --no-deps zenith admin sources

notify: ## Notification channels and delivery log
	$(COMPOSE) run --rm --no-deps zenith admin notify

notify-test: ## Send a real test message to every configured channel
	$(COMPOSE) run --rm --no-deps zenith admin notify --test

browse: ## Open the browse page
	@echo "http://localhost:$(API_PORT)/  — discovered models"
	@command -v xdg-open >/dev/null && xdg-open "http://localhost:$(API_PORT)/" >/dev/null 2>&1 || true

console: ## Interactive operator shell
	$(COMPOSE) run --rm --no-deps zenith admin console

status: ## One-shot dependency board
	@$(COMPOSE) run --rm --no-deps zenith admin status

watch: ## Live dependency board; Ctrl-C to stop
	$(COMPOSE) run --rm --no-deps zenith admin watch

config: ## Effective configuration, credentials removed. make config s=redis
	@$(COMPOSE) run --rm --no-deps zenith admin config $(s) $(if $(all),--all,)

ping: ## Probe dependencies. make ping d=redis
	@$(COMPOSE) run --rm --no-deps zenith admin ping $(d)

wait: ## Block until dependencies are ready. make wait timeout=120
	@$(COMPOSE) run --rm --no-deps zenith admin wait --timeout $(or $(timeout),60)

routes: ## The HTTP route table this build serves
	@$(COMPOSE) run --rm --no-deps zenith admin routes

# ── Verification ─────────────────────────────────────────────────────────────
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
