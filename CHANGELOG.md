# Changelog

All notable changes to Zenith are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
track the delivery phases: the minor version is the phase number, so `0.2.0` is Phase 2.
Nothing is released until a phase is approved at its gate.

## [Unreleased]

### Added — comparison, notifications, and a web application

- **Model comparison.** Select two to six models and compare them field by field.
  Deliberately never declares a winner: no benchmark has been ingested, so it compares
  *specifications*, marks extremes only where every model has a value, and states its
  own limits in the payload — a caveat in the documentation is a caveat nobody reads.
- **Notifications.** Telegram, Discord, and generic webhooks, going through the same
  platform fetcher as every other outbound call. The delivery log's primary key is
  `(channel, release)`, so a duplicate is impossible even across replicas, retries and
  restarts — a duplicated message destroys trust in the feed faster than a missed one.
  Suppressed messages are recorded with the reason, so "why was I not told?" has an
  answer.
- **Web application.** Six views — overview, models, compare, feed, sources, alerts —
  with search, sorting, multi-select and a delivery log. Still no build step and nothing
  loaded from the internet; Phase 13 owns the real TypeScript dashboard.
- **`POST` support in the fetcher**, so notifications cannot become a second, unpoliced
  way out of the process. Notification hosts join the same egress allowlist.
- **`zenith admin notify [--test]`**, `make notify`, `make notify-test`.
- **`ZENITH_NOTIFY_*` settings.** Every channel is optional and silent until configured.

### Known gaps

- Comparison is specifications only. Benchmarks are Phase 7 and are the thing that
  would make it mean something.
- No Slack, no email, no templates, no dead-letter queue — Phase 11 owns those.
- Notification retry is the fetcher's; there is no scheduled redelivery of a message
  that failed permanently.


### Added — the walking skeleton

A thin vertical slice from a real source to a page a person can read, decided in
[ADR-0023](docs/adr/0023-walking-skeleton-before-phase-completion.md). It deliberately
crosses phases 3-5 in narrow form; the phases still own their subjects and will
generalise this.

- **Domain layers, first code in `modules/`.** `discovery` (announcements, releases,
  deduplication, significance) and `catalog` (providers, models, normalisation,
  per-field provenance). Both import nothing but stdlib and `shared.kernel`.
- **Significance filtering.** The rule that keeps Hugging Face's firehose — thousands of
  quantisations, adapters, merges and re-uploads a day — from flooding the pipeline.
  Every verdict carries its reasons, and nothing is discarded: noise is recorded, not
  dropped.
- **Platform fetcher** (`platform/http`). The one place an HTTP client exists, applying
  allowlist, rate limit, timeout, failure classification and jittered retry in that
  order. Egress is restricted to domains a connector declares.
- **Content-addressed raw capture** (`platform/storage/capture.py`). Responses are
  stored before anything parses them (ADR-0013); the object key is the sha256 of the
  bytes, so a capture reference is self-verifying.
- **Hugging Face models connector.** Rung 1, trust tier T1.
- **Five tables** (migration `0002`): `providers`, `models`, `announcements`,
  `releases`, `connector_status`, with repositories and a unit of work per module.
- **Preview REST API** under `/api` and a **browse page** at `/`. Unversioned on
  purpose — Phase 12 owns the published contract.
- **`zenith admin discover` and `zenith admin sources`**, plus `make discover`,
  `make sources`, `make browse`.
- **`ZENITH_DISCOVERY_*` settings.** Autopoll is off by default: a stack that starts
  fetching the public internet the moment it boots is a surprise.

### Changed

- `migrations/env.py` now sets `target_metadata`, so autogenerate works — a Phase 2
  carry-forward item, closed.
- `httpx` moved from dev to runtime dependencies; it is banned everywhere except
  `platform/http`, which is the exemption that makes the rule enforceable.
- Redaction vocabulary moved to `shared/kernel/redaction.py` so the log processor and
  the operator config view cannot drift apart.

### Known gaps

- Context length is absent from the Hugging Face models endpoint; it needs a per-model
  fetch of `config.json`, which is Phase 6. Pinned by a test so the day it changes, we
  find out.
- No circuit breaker and no *distributed* rate limiter — one connector can exercise
  neither. Phase 4 owns both.
- Deduplication is written for cross-source matching but only ever exercised against one
  source.


### Added

- **Operator CLI.** `zenith admin` grew from one command to eleven: `diagnose`,
  `status`, `watch`, `ping`, `wait`, `config`, `info`, `probes`, `routes`, `console`,
  `help`. Everything reports; nothing mutates, so they are safe against a production
  process. `ping`, `wait`, and `diagnose` exit non-zero when a *required* dependency is
  down, so they compose into scripts.
- **Interactive operator shell.** `zenith admin console` builds the object graph once
  and answers as many questions as you type, instead of paying container start-up,
  settings validation, and pool construction per question. Reads a pipe as happily as a
  terminal; a typo re-prompts rather than ending the session.
- **Operator console.** A read-only page at `/ops` — process facts, every dependency
  with latency and a short history, and (in debug mode) the effective configuration.
  One self-contained document: no CDN, no build step, no framework, because the host it
  is for has no egress. Served by workers and the scheduler on their health port too.
- **`GET /ops/info`** — version, role, environment, uptime, and wiring.
  **`GET /ops/config`** — effective configuration, credentials removed, debug mode only.
  Both outside the published OpenAPI document, as `/metrics` already is: an operational
  surface, not a versioned promise. The product API is Phase 12.
- **`ZENITH_API_OPS_CONSOLE`** (default `true`) — turns the console off without
  turning the health endpoints off with it.
- **`Lifecycle.started_at` / `uptime_s`**, measured against the injected clock. `None`
  before startup completes: a process that never became ready has no uptime worth
  reporting, and reporting zero hides that.
- **`shared/kernel/redaction.py`** — one definition of "credential-shaped", shared by
  the log processor and the config view, which then apply it differently on purpose:
  logs blank outright, the config view scrubs userinfo and keeps the host.
- **`Settings.describe_full()`** — every setting as an operator reads it, marked `env`
  or `default`.
- **Tests.** 118 → 214. New: redaction rules, the CLI commands, the console session,
  the `/ops` endpoints, and lifecycle uptime. `make smoke` gained three assertions,
  including that the config view carries no `user:password@`.

### Fixed

- `scrub_url_credentials` guarded `urlsplit` but not the lazy attribute access after
  it — `SplitResult.port` raises at *access* time, so a malformed locator such as
  `redis://u:p@host:not-a-port/0` would have propagated a `ValueError` out of the
  middle of a config dump instead of being redacted. Found by the regression test that
  was written before the fix.

## [0.2.0] — 2026-08-04 — Phase 2: Infrastructure

The first phase that produces running code. Infrastructure only: no domain logic, no
connectors, no schema.

### Added

- **Licence.** MIT (`LICENSE`), decided in
  [ADR-0021](docs/adr/0021-mit-license.md).
- **Source tree.** `src/zenith/` materialised to the Phase 1 specification
  (`docs/architecture/09-folder-structure.md`): `bootstrap/`, `shared/`, `platform/`,
  `modules/`, `interfaces/`. Module packages exist and are empty by design — each is
  filled by the phase that owns it.
- **Role dispatch.** One image, many roles. `python -m zenith <role>` runs `api`,
  `worker`, `scheduler`, `migrate`, or `admin` from the same artifact.
- **Typed configuration.** `ZENITH_`-prefixed environment variables validated into a
  frozen settings object at boot; invalid configuration terminates the process with a
  readable message instead of degrading at runtime. `.env.example` is the contract and
  CI verifies it covers every required key.
- **Structured logging.** `structlog` to stdout as JSON (console renderer for local
  TTYs), with a correlation id bound to the execution context and present on every line.
- **Health checks.** Four distinct endpoints — `/health/live`, `/health/ready`,
  `/health/startup`, `/health/dependencies` — served by the API and, on a side port, by
  every worker and the scheduler. Liveness depends on nothing.
- **Graceful shutdown.** SIGTERM stops new work, drains in-flight work within a bounded
  grace period, releases leases, closes pools, and exits 0.
- **Scheduler singleton.** Redis lease with renewal, so two schedulers can never both
  fire the same trigger — including during a rolling restart.
- **Compose stack.** PostgreSQL 16, Redis 7, MinIO, API, migrator, workers, scheduler,
  n8n, Caddy, and the OpenTelemetry/Prometheus/Grafana profile, across the six profiles
  `core`, `workers`, `orchestration`, `observability`, `edge`, `dev`.
- **Two images.** `docker/Dockerfile` (application, ~200 MB) and
  `docker/Dockerfile.browser` (Chromium, isolated per ADR-0017). Both non-root,
  read-only root filesystem, dropped capabilities.
- **Migration harness.** Alembic wired to the async engine and run as a separate
  `migrator` role. The baseline revision is deliberately empty — the schema is Phase 3.
- **Quality gates.** `ruff`, `mypy --strict`, `import-linter` contracts R1–R9,
  coverage thresholds, secret scanning, and env/licence consistency checks, wired into
  `make check`, pre-commit, and CI.
- **Edge proxy.** Caddy, decided in [ADR-0022](docs/adr/0022-caddy-edge-proxy.md).

### Changed

- `.gitignore` rewritten for Python, Docker, and tooling artefacts. `docs/` and
  `zenith-brain/` remain untracked by the owner's choice.
- `README.md` — licence stated; phase status updated; a "Running it" section added.
- `CLAUDE.md` — repository map extended with the paths Phase 2 created, plus the
  `make check` habit.
- `docs/adr/README.md` — index extended with ADR-0021 and ADR-0022.

### Fixed

Defects found by the gates and by running the stack, all in Phase 2's own code:

- The health side-server assigned `uvicorn.Server.install_signal_handlers`, which no
  longer exists in uvicorn 0.34 (it is `capture_signals`). The assignment silently
  created a dead attribute while uvicorn still hijacked SIGTERM — so a worker would have
  stopped serving health while continuing to consume. Now a `capture_signals` override.
- `structlog` was configured with `add_logger_name` alongside `PrintLoggerFactory`,
  which raises `AttributeError` on the first log call in every role. Everything now
  routes through one stdlib handler.
- Settings validation reported only the first bad variable, with a bare field name and
  no `ZENITH_` prefix. Sections are now validated individually and their failures
  collected, so one restart reveals every problem.
- The scheduler runner instantiated `RedisLease` directly, breaking import contracts R5
  and R7. The `Lease` protocol moved to `shared/kernel/`, and the composition root now
  builds the adapter.
- `scripts/smoke.sh` invoked `compose run migrator current`, which replaces the
  service's command and became `zenith current` — an unknown role. Both scripts also
  omitted `--env-file`, which Compose resolves relative to the compose file's directory.
- Both Dockerfiles carried a `# syntax=` directive, making every build fetch a BuildKit
  frontend from docker.io for features the built-in frontend already has.
- The test suite read the developer's `.env`, so creating one for a local bring-up made
  six tests fail. The environment fixture now moves the working directory.

### Notes

- Phase 2 adds no domain code. `modules/*/` contain package markers and docstrings only.
- Workers start, serve health, and shut down cleanly, but consume nothing: the queue
  consumer loop arrives with the connector framework in Phase 4.
- Verified: 128 tests passing, 84% coverage, 8/8 import contracts with zero exemptions,
  and the bring-up gate at 11/11 against the running stack.

## [0.1.0] — 2026-08-03 — Phase 1: System Architecture

### Added

- `docs/architecture/` — twelve documents: layers, components, data flow, service
  responsibilities, technology choices, scalability, security, deployment, folder
  structure, testing strategy, risks, deferred work.
- `docs/adr/` — twenty accepted decision records, each naming its rejected alternative.
- `zenith-brain/` — the Obsidian knowledge vault.
- `CLAUDE.md` — the working agreement for agents.

## [0.0.0] — 2026-08-03 — Phase 0: Product Discovery

### Added

- `prd.md` — vision, requirements, personas, metrics, roadmap.
- `README.md`.
