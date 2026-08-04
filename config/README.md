# config/

Declarative configuration: data, versioned with the code, containing no secrets.

A connector config declares `api_key_env: ZENITH_GITHUB_TOKEN` — the *name* of an
environment variable. The value comes from the environment at runtime and never appears
in this directory, in the database, or in a log line.

| Directory | Contents |
| --- | --- |
| `connectors/` | One YAML per source, plus `_schema.json` |
| `benchmarks/` | Categories and the benchmark registry as data |
| `competition/` | Similarity dimension weights and thresholds |
| `charts/` | Chart presets and versioned theme definitions |
| `prompts/` | Versioned prompt templates, one file per version |
| `channels/` | Channel definitions and subscription rules |

## Why files rather than database rows

Because they are decisions, and decisions belong in review. Adding a benchmark should
be a diff someone approves, not an `UPDATE` someone runs — and a config change is then
bisectable and revertable with the same tools as a code change.

## Why files rather than code

Adding a source or a benchmark must touch exactly one place, and that place must not
be Python, or every addition becomes a deploy.
