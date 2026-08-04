#!/usr/bin/env bash
# Starts Postgres, Redis, and MinIO, applies migrations, then runs Zenith.
#
# The data directory is initialised on first boot and reused afterwards, so a mounted
# volume survives container replacement.

set -euo pipefail

DATA_DIR="${ZENITH_DATA_DIR:-/var/lib/zenith}"
PGDATA="$DATA_DIR/postgres"
REDIS_DIR="$DATA_DIR/redis"
MINIO_DIR="$DATA_DIR/minio"
LOG_DIR="$DATA_DIR/log"

mkdir -p "$PGDATA" "$REDIS_DIR" "$MINIO_DIR" "$LOG_DIR"

log() { printf '%s  [standalone] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

pids=()

shutdown() {
    log "stopping"
    # Zenith first so it drains while its dependencies are still up.
    [[ -n "${app_pid:-}" ]] && kill -TERM "$app_pid" 2>/dev/null && wait "$app_pid" 2>/dev/null
    pg_ctl -D "$PGDATA" -m fast stop >/dev/null 2>&1 || true
    for pid in "${pids[@]}"; do
        kill -TERM "$pid" 2>/dev/null || true
    done
    wait 2>/dev/null || true
    log "stopped"
    # The trap fires while `wait` is blocked, which would otherwise exit 143.
    exit 0
}
trap shutdown TERM INT

wait_for() {
    local name="$1" check="$2" tries=60
    while (( tries-- > 0 )); do
        if eval "$check" >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    log "$name did not come up; see $LOG_DIR"
    return 1
}

# ── Postgres ────────────────────────────────────────────────────────────────
if [[ ! -s "$PGDATA/PG_VERSION" ]]; then
    log "initialising postgres"
    chmod 700 "$PGDATA"
    initdb -D "$PGDATA" -U zenith --auth=trust --encoding=UTF8 >"$LOG_DIR/initdb.log" 2>&1
    echo "listen_addresses = '127.0.0.1'" >>"$PGDATA/postgresql.conf"
    echo "shared_buffers = 256MB" >>"$PGDATA/postgresql.conf"
fi

pg_ctl -D "$PGDATA" -l "$LOG_DIR/postgres.log" -o "-k /var/run/postgresql" -w start
wait_for postgres "pg_isready -h 127.0.0.1 -U zenith"

if ! psql -h 127.0.0.1 -U zenith -lqt | cut -d'|' -f1 | grep -qw zenith; then
    createdb -h 127.0.0.1 -U zenith zenith
fi

# ── Redis ───────────────────────────────────────────────────────────────────
redis-server \
    --dir "$REDIS_DIR" \
    --bind 127.0.0.1 \
    --appendonly yes \
    --save '' \
    --logfile "$LOG_DIR/redis.log" \
    --daemonize no &
pids+=($!)
wait_for redis "redis-cli -h 127.0.0.1 ping"

# ── MinIO ───────────────────────────────────────────────────────────────────
MINIO_ROOT_USER="${ZENITH_S3_ACCESS_KEY}" \
MINIO_ROOT_PASSWORD="${ZENITH_S3_SECRET_KEY}" \
    minio server "$MINIO_DIR" \
    --address 127.0.0.1:9000 \
    --console-address 0.0.0.0:9001 \
    >"$LOG_DIR/minio.log" 2>&1 &
pids+=($!)
wait_for minio "curl -fsS http://127.0.0.1:9000/minio/health/live"

# ── Zenith ──────────────────────────────────────────────────────────────────
log "applying migrations"
python -m zenith migrate upgrade head

log "starting zenith ($*)"
python -m zenith "$@" &
app_pid=$!
wait "$app_pid"
