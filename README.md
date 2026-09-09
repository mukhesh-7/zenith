# Zenith

Zenith is an AI model intelligence platform. It watches the places where new AI
models are announced, records what was released, collects and normalizes the benchmark
numbers attached to it, works out which existing models it should honestly be compared
against, draws the charts, writes the analysis, publishes the report, and keeps every
version of all of it forever.

It exists because the work it does is otherwise done by hand, once, badly, and thrown
away. A model is announced, someone reads the blog post, copies a benchmark table into a
spreadsheet, builds a chart, writes a summary in a chat thread, and the whole thing is
stale a week later with no record of where any of the numbers came from. Zenith does
the same work continuously, with provenance, and does not forget.

This is not an automation script. It is a product, built to run as the internal
intelligence system of an organization that takes the model landscape seriously.

## Running it

```bash
make run
```

One container with Postgres, Redis, MinIO, and the application inside it. Needs Docker
and nothing else. Then open **http://localhost:8000/ops** — a read-only operator
console showing what the process is, which dependencies answered, and how fast.

Or ask the same questions from a terminal:

```bash
make diagnose    # configuration and every dependency, once
make console     # interactive operator shell
```

The other two ways run the same build:

```bash
make up          # data services as separate containers, application as one more
make run-local   # application from source on the host, services in Docker
```

The application never knows which one it is: endpoints come from environment
variables, so the same artifact runs against bundled services, containerised services,
or ones you already operate. `docs/operations/running.md` has the detail, including how
to share the image with someone else.

## What it does

**Discovers.** Official blogs, GitHub releases and organizations, Hugging Face models and
papers, ModelScope, inference marketplaces, Ollama, leaderboards, arXiv, and community
sources. Sources are plugins. Adding one does not touch the core.

**Records.** Provider, family, version, architecture, parameter counts, context length,
modalities, license, release date, weights, papers, and API availability — each field
kept with the source it came from.

**Normalizes.** Every benchmark score is stored with the methodology it was measured
under: shot count, chain of thought, subset, harness, version, and date. Scores measured
differently are not silently compared. When a comparison would be invalid, Zenith
says so instead of producing a number.

**Rates its own confidence.** Sources have trust tiers. Vendor self-reported scores are
flagged as such. Independent corroboration raises confidence; aggregators restating a
single original source do not. Every figure carries a confidence value, and every claim
carries a reference.

**Compares.** Competitors are selected automatically from parameter class, architecture,
use case, release window, license, context length, modalities, and demonstrated
capability — each with a written rationale, not an intuition.

**Draws.** Grouped bars, radar profiles, leaderboards, historical trends, latency, cost,
and hardware charts, generated entirely in code, in PNG, SVG, and PDF. No chart in this
system is ever made by hand.

**Explains.** Each report answers a fixed set of questions: what was released, by whom,
why it matters, which benchmarks moved, who the competitors are, where it wins, where it
loses, who should use it, what hardware it needs, what the license permits, how to serve
it, what it means commercially, what it means for research, how confident we are, and
where every statement came from. The analysis is written only from evidence the platform
has already collected and stored.

**Delivers.** Telegram first, then Slack, Discord, email, and webhooks, with charts
attached and delivery that retries and never duplicates.

**Remembers.** Benchmark scores are never overwritten; corrections become new revisions.
Reports are versioned. Every generated artifact records the frozen snapshot it was built
from. The platform can reconstruct what it knew on any past date, and show how any model,
benchmark, or provider evolved.

## What it does not do

It does not run benchmark evaluations. It collects and normalizes results published by
others, and it is careful about the difference.

It does not host or serve models.

It does not scrape sources that prohibit it, and it does not republish other people's
content wholesale.

It is not a news aggregator. Funding rounds, hiring, and industry gossip are out of
scope. Models, benchmarks, and the competitive field are the whole subject.

It does not publish a claim it cannot source.

## How it is built

A modular monolith in Python, organized by clean architecture: a domain layer that
imports nothing, use cases that depend only on abstractions, and infrastructure adapters
that are replaceable. Eight bounded contexts — discovery, catalog, benchmarking,
competition, visualization, analysis, delivery, and knowledge — communicate through
domain events, never by reaching into each other.

One codebase runs as several process roles: an API, an ingest worker, a rendering worker,
an analysis worker, an isolated browser worker, a delivery worker, and a scheduler. Each
scales on its own queue, because scraping, rendering, and language-model work have
nothing in common except that they are all slow in different ways. At one-host volumes
`zenith serve` runs them all in a single process; splitting a role out is a command
change, because they never talk to each other except through Postgres and Redis.

PostgreSQL is the only system of record. Redis carries events, caches reads, holds locks,
and enforces rate limits, and nothing in it is authoritative. MinIO holds the bytes.
State changes and the events they produce are committed in the same transaction, so the
pipeline cannot silently lose work. Every stage can be replayed from stored raw captures,
which means a better parser or a better prompt can be applied to the entire history.

n8n orchestrates. It holds no business logic, and it has no network route to the
database, the cache, or the object store. If it were deleted, nothing that matters would
break.

The language model has no tools, no database, and no network. It receives a frozen
evidence set and returns structured output whose every claim must resolve to something in
that set. This is deliberate: the platform reads untrusted pages from the open internet,
and the worst outcome of a hostile one should be a wrong paragraph, not a wrong action.

## Status

The platform underneath the product is built and running: configuration, migrations,
health checks, leader election, structured logging, graceful shutdown, the container
topology, and an operator surface — a console at `/ops` and a `zenith admin` CLI — for
inspecting all of it.

On top of it sits a **walking skeleton**: one thin vertical slice that works end to end.
It polls the Hugging Face models API, stores the raw response before parsing it, filters
out the quantisations and adapters that make up most of that firehose, deduplicates what
is left into releases, and catalogues each model with per-field provenance that resolves
back to the stored bytes. You can watch it happen:

```bash
make up && make migrate && make discover
open http://localhost:8000/
```

The web app has six views: overview, models, compare, feed, sources and alerts. Select
two to six models to compare them, and configure Telegram or Discord to be told when
something new lands — see `PROJECT.md` for the two-minute version.

That slice is **not the product**. The biggest thing still missing is benchmarks: model
comparison exists, but it compares declared specifications, so nothing here yet knows
which model is *better* — and it is written to refuse to imply otherwise. Charts, the
analysis LLM and reports are also absent. Each is listed against the phase that owns it,
so "missing" is never confused with "forgotten". The slice was built deliberately ahead
of those phases, once, for a recorded reason:
[ADR-0023](docs/adr/0023-walking-skeleton-before-phase-completion.md).

Delivered in reviewed stages; the roadmap and what is currently in scope are in
`zenith-brain/`.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) covers the setup, the five architectural rules, and
what this project deliberately refuses to do. Security problems go to
[SECURITY.md](SECURITY.md), never a public issue.

`make check` is the gate: formatting, linting, `mypy --strict`, the import contracts and
the configuration checks. The test suite is kept locally and not published, so `make
check` skips it on a clean clone — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation

`prd.md` — vision, requirements, personas, metrics, and roadmap.

`docs/architecture/` — the system architecture: layers, components, data flow, service
responsibilities, technology choices, scalability, security, deployment, folder
structure, testing strategy, risks, and deferred work.

`docs/adr/` — decision records, each with the alternative it rejected and the reason.

`docs/operations/` — how to run it, and what to do when it will not start.

`zenith-brain/` — an Obsidian vault holding the project's knowledge as a linked graph:
every concept, decision, connector, benchmark, module, and stage as its own note. It is
the working memory for both people and agents on this project, and it is expected to grow
with every change made anywhere else in the repository.

`CLAUDE.md` — the working agreement for agents contributing to this project.

## License

MIT — see [LICENSE](LICENSE). The reasoning, including what permissive licensing gives
up, is recorded in [ADR-0021](docs/adr/0021-mit-license.md).
