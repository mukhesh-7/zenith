#!/usr/bin/env bash
# Wait for every running Zenith container to report healthy.
#
# `docker compose up -d` returns as soon as containers are *created*, not when they are
# *working*. Without this, `make up && make smoke` fails roughly half the time and looks
# like a flaky stack rather than a race in the script.

set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker/docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"

# `--env-file` is not optional here. Compose sets the project directory to the compose
# file's own directory, so `-f docker/docker-compose.yml` makes it look for
# `docker/.env` — which does not exist — and every `${VAR:?}` interpolation then fails
# with a message that reads like a missing variable rather than a missing file.
compose() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }
TIMEOUT="${HEALTH_TIMEOUT:-180}"
INTERVAL=3

echo "Waiting up to ${TIMEOUT}s for containers to become healthy..."

deadline=$(( SECONDS + TIMEOUT ))
while (( SECONDS < deadline )); do
    unhealthy=""
    starting=""

    while read -r name state health; do
        [[ -z "$name" ]] && continue
        # Run-to-completion containers are healthy when they have exited cleanly.
        if [[ "$state" == "exited" ]]; then
            continue
        fi
        case "$health" in
            healthy|"") ;;
            starting)   starting+="$name " ;;
            *)          unhealthy+="$name($health) " ;;
        esac
    done < <(compose --profile "*" ps --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null)

    if [[ -z "$starting" && -z "$unhealthy" ]]; then
        echo "All containers healthy after ${SECONDS}s."
        compose --profile "*" ps --format 'table {{.Service}}\t{{.State}}\t{{.Health}}'
        exit 0
    fi

    [[ -n "$starting" ]] && echo "  starting: $starting"
    [[ -n "$unhealthy" ]] && echo "  unhealthy: $unhealthy"
    sleep "$INTERVAL"
done

echo "TIMEOUT after ${TIMEOUT}s. Current state:" >&2
compose --profile "*" ps --format 'table {{.Service}}\t{{.State}}\t{{.Health}}' >&2
echo "" >&2
echo "Logs from anything not healthy:" >&2
compose --profile "*" logs --tail=40 >&2
exit 1
