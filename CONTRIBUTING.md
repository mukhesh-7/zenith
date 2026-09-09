# Contributing to Zenith

Thanks for taking the time. This project has a few conventions that are stricter than
usual, and they exist for reasons that are written down — please read this before your
first pull request.

## Getting set up

```bash
make install     # locked dependency set (uv)
make hooks       # pre-commit
make env         # .env from the documented template
make up          # the stack
make check       # every gate CI runs
```

You need Docker for the stack and the integration tests; everything else runs on the
host. `make check` needs neither.

## Before you open a pull request

```bash
make check
```

That runs formatting, linting, `mypy --strict`, the import contracts, both configuration
checks, and the unit and API test tiers. CI runs the same thing, so a green `make check`
means a green build.

If `make contracts` fails, the fix is almost never an exemption — it is usually telling
you the object was built in the wrong place. That has happened more than once.

## The five rules

Non-negotiable, and mechanically enforced by `.importlinter`:

1. **The domain layer imports nothing.** No FastAPI, no SQLAlchemy, no HTTP client, no
   LLM SDK. If it cannot be unit-tested with zero infrastructure, it is in the wrong
   layer.
2. **Dependencies point inward.** Infrastructure → application → domain, never the
   reverse.
3. **Orchestrators hold no logic.** n8n may call the API and react to events. It may not
   transform domain data or touch a datastore.
4. **Everything crossing a boundary is a contract.** Ports are explicit protocols;
   events have versioned schemas; the API has an OpenAPI document.
5. **Nothing is lost.** Raw captures, score revisions and report versions are
   append-only. Deletion is logical.

Plus the standing rules: only `modules/<x>/api.py` is importable from outside module
`<x>`; only `bootstrap/` builds concrete adapters; no bare HTTP outside
`platform/http`; no `datetime.now()` outside an injected `Clock`; **no secret in code,
config, the database, logs, or error responses**.

## Tests

**The `tests/` directory is not published.** It is kept on disk and run locally, the
same way `docs/` and `zenith-brain/` are — a deliberate choice by the maintainer. A
clean clone therefore has no tests, `make check` skips the test step, and CI reports the
test jobs as having nothing to run.

If you are contributing, say so on the issue and the maintainer can share the suite, or
write the tests your change needs and include them in the pull request. The conventions
still apply:

- Fakes over mocks, recorded fixtures over live network, deterministic always.
- **Every bug becomes a regression test before it is fixed.** If you are fixing
  something, the diff should contain a test that fails without your change.
- A flaky test is a defect, not noise.

## Decisions

A decision that is expensive to reverse gets an ADR in `docs/adr/`. Every ADR must name
the **rejected alternative** and the **costs accepted** — a decision without a rejected
alternative is a habit, and an ADR listing only benefits is marketing.

Write the ADR *before* changing a module boundary, adding or removing a technology, or
granting an exemption to one of the five rules.

## Phases

Zenith is delivered in gated phases (`docs/` and the vault). Work outside the current
phase is not started without a recorded exemption — see
[ADR-0023](docs/adr/0023-walking-skeleton-before-phase-completion.md) for what one looks
like when it is justified.

## Commit messages

Imperative mood, one concern per commit, and explain *why* in the body when the change
is not self-evident. The diff already says what changed.

## What this project will not do

Stated so nobody spends a weekend on a PR that cannot be merged:

- Run benchmark evaluations (we collect and normalise; we do not measure)
- Host or serve models
- Put business logic in the orchestrator
- Mutate a historical observation
- Publish a claim without a resolvable source
- Scrape a source that prohibits it
- Give the analysis LLM tools, database access, or network access
