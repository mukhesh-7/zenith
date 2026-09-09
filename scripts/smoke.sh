#!/usr/bin/env bash
# Asserts a running stack: health green, dependencies reachable, schema at head.

set -euo pipefail

API="${ZENITH_API_URL:-http://localhost:8000}"
COMPOSE_FILE="${COMPOSE_FILE:-docker/docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"

# `--env-file` is not optional here. Compose sets the project directory to the compose
# file's own directory, so `-f docker/docker-compose.yml` makes it look for
# `docker/.env` — which does not exist — and every `${VAR:?}` interpolation then fails
# with a message that reads like a missing variable rather than a missing file.
compose() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }


pass=0
fail=0

check() {
    local name="$1"; shift
    if "$@" >/dev/null 2>&1; then
        printf '  \033[32m✓\033[0m %s\n' "$name"
        pass=$(( pass + 1 ))
    else
        printf '  \033[31m✗\033[0m %s\n' "$name"
        fail=$(( fail + 1 ))
    fi
}

json_field() {
    # Extract a top-level string field without requiring jq.
    grep -o "\"$2\"[[:space:]]*:[[:space:]]*\"[^\"]*\"" <<<"$1" | head -1 | sed 's/.*"\([^"]*\)"$/\1/'
}

echo "Zenith smoke test"
echo "================="
echo
echo "Health endpoints"

check "liveness responds"          curl -fsS "${API}/health/live"
check "startup complete"           curl -fsS "${API}/health/startup"
check "readiness green"            curl -fsS "${API}/health/ready"
check "dependency detail served"   curl -fsS "${API}/health/dependencies"
check "metrics exposed"            curl -fsS "${API}/metrics"

echo
echo "Operator surface"

check "console page served"        curl -fsS "${API}/ops"
check "process info served"        curl -fsS "${API}/ops/info"

# The console must work on a host with no egress — that is the host it is for.
if curl -fsS "${API}/ops" 2>/dev/null | grep -q 'https://'; then
    printf '  \033[31m✗\033[0m console loads nothing from the internet\n'
    fail=$(( fail + 1 ))
else
    printf '  \033[32m✓\033[0m console loads nothing from the internet\n'
    pass=$(( pass + 1 ))
fi

# The assertion that matters: no credential reaches an unauthenticated caller.
if curl -fsS "${API}/ops/config" 2>/dev/null \
    | grep -qE '"value"[[:space:]]*:[[:space:]]*"[^"]*://[^"]*:[^"@]+@'; then
    printf '  \033[31m✗\033[0m config view leaks a credential\n'
    fail=$(( fail + 1 ))
else
    printf '  \033[32m✓\033[0m config view carries no credential\n'
    pass=$(( pass + 1 ))
fi

echo
echo "Dependencies"

deps=$(curl -fsS "${API}/health/dependencies" 2>/dev/null || echo '{}')
for dependency in postgres redis object-storage migrations; do
    if grep -q "\"name\"[[:space:]]*:[[:space:]]*\"${dependency}\"" <<<"$deps" \
        && ! grep -q "\"name\"[[:space:]]*:[[:space:]]*\"${dependency}\"[^}]*\"status\"[[:space:]]*:[[:space:]]*\"failed\"" <<<"$deps"; then
        printf '  \033[32m✓\033[0m %s reachable\n' "$dependency"
        pass=$(( pass + 1 ))
    else
        printf '  \033[31m✗\033[0m %s\n' "$dependency"
        fail=$(( fail + 1 ))
    fi
done

echo
echo "Migrations"

# `run migrator <args>` REPLACES the service's command, so the role must be named:
# `migrator current` becomes `zenith current`, which is not a role. The revision line
# from `alembic current --verbose` reads "Rev: <id> (head)" when the schema is current.
if compose run --rm --no-deps migrator migrate current 2>&1 \
    | grep -qE '^Rev: .+\(head\)'; then
    printf '  \033[32m✓\033[0m schema is at head\n'
    pass=$(( pass + 1 ))
else
    printf '  \033[31m✗\033[0m schema is not at head\n'
    fail=$(( fail + 1 ))
fi

echo
echo "Correlation id"

header=$(curl -fsS -D - -o /dev/null -H 'X-Correlation-ID: smoke-test-001' \
    "${API}/health/live" 2>/dev/null | grep -i '^x-correlation-id:' || true)
if grep -qi 'smoke-test-001' <<<"$header"; then
    printf '  \033[32m✓\033[0m inbound correlation id is adopted and echoed\n'
    pass=$(( pass + 1 ))
else
    printf '  \033[31m✗\033[0m correlation id not echoed (got: %s)\n' "${header:-none}"
    fail=$(( fail + 1 ))
fi

echo
echo "------------------------------------"
printf 'passed: %d   failed: %d\n' "$pass" "$fail"

if (( fail > 0 )); then
    echo
    echo "Try: make diagnose, make logs, or make console for an interactive session." >&2
    exit 1
fi

echo "All checks passed."
