# Zenith — where it stands

Discovers AI model releases, catalogues them with traceable provenance, compares them,
and tells you when something lands.

## Run it

```bash
make env && make up          # build + start (Docker must be running)
make migrate                 # create the schema
make discover                # poll Hugging Face now
open http://localhost:8000/  # the app
```

`make down` stops · `make nuke` deletes data · `make check` runs every gate.

To get notified, add to `.env` and `make up` again, then `make notify-test`. Nothing is
sent until you do:

```bash
ZENITH_NOTIFY_TELEGRAM_BOT_TOKEN=...   # from @BotFather
ZENITH_NOTIFY_TELEGRAM_CHAT_ID=...     # both halves needed
ZENITH_NOTIFY_DISCORD_WEBHOOK_URL=...  # or Discord instead
ZENITH_DISCOVERY_AUTOPOLL=true         # poll every 15 min unattended
```

## Done

- **Phases 0–2** — requirements, architecture, 23 ADRs; config, health, migrations,
  leader election, graceful shutdown, Compose, operator CLI and `/ops` console.
- **Vertical slice** — Hugging Face connector → raw capture → significance filter →
  dedup → catalogue. Six tables. Every field records where it came from and which bytes
  prove it. Filters the ~⅓ of Hugging Face that is quantisations, adapters and merges,
  keeping each rejection with its reason.
- **This round** — web app (overview, models, compare, feed, sources, alerts), model
  comparison, Telegram/Discord alerts with an idempotent delivery log.

## Not done

**No benchmarks.** Comparison is specifications only — nothing here knows which model is
*better*, and the page says so. That is the biggest gap.

| Phase | Adds |
| --- | --- |
| 3–4 | Real schema, outbox, retention; circuit breaker, distributed rate limiting |
| 5–6 | More connectors (GitHub, arXiv, RSS); per-model enrichment |
| **7** | **Benchmark ingestion — what makes comparison mean anything** |
| 8–10 | Competitor selection; charts; LLM analysis over a frozen evidence set |
| 11–13 | Slack/email, dead-letter queue; versioned auth'd API; TypeScript dashboard |
| 14–15 | Alert rules, dashboards, full test tiers |

## Rules that do not bend

Domain imports nothing · dependencies point inward · modules never import each other ·
capture before parse · nothing is deleted · no secret in code, logs or errors · no bare
HTTP outside `platform/http` · benchmark scores are observations, never facts.

Enforced by `make check`: ruff, `mypy --strict`, 8 import contracts (0 exemptions),
435 tests. The reasoning lives in `zenith-brain/` (start at `Zenith Brain.md`) and in
`docs/adr/`, each ADR naming what it rejected and cost.
