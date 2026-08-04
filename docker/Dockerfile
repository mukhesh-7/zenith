# The application image. One artifact, many roles; the role is the command.
#
#   docker build -f docker/Dockerfile -t zenith:dev .
#   docker run zenith:dev serve
#
# Needs Postgres, Redis, and an S3 endpoint. For a container that brings its own, see
# Dockerfile.standalone.
#
# No `# syntax=` directive: pinning an external BuildKit frontend makes every build
# fetch it from a registry first, for features the built-in frontend already has.

FROM python:3.12-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.5.14 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies in their own layer: they change far less often than source.
COPY pyproject.toml uv.lock* ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev 2>/dev/null \
    || uv sync --no-install-project --no-dev

FROM python:3.12-slim-bookworm AS runtime

# tini forwards SIGTERM to the application. Without an init, the signal reaches a shell
# that ignores it, graceful shutdown never runs, and every stop ends in SIGKILL.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tini curl \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 1001 zenith \
    && useradd --system --uid 1001 --gid zenith --no-create-home --shell /usr/sbin/nologin zenith

WORKDIR /app

COPY --from=builder --chown=zenith:zenith /app/.venv /app/.venv

# Run from source rather than installing the package: alembic.ini and migrations/ stay
# at a fixed path relative to the code, which is how the migration probe finds them.
COPY --chown=zenith:zenith src/ /app/src/
COPY --chown=zenith:zenith migrations/ /app/migrations/
COPY --chown=zenith:zenith alembic.ini /app/alembic.ini

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONFAULTHANDLER=1

USER zenith

EXPOSE 8000 8001

# Liveness only. A dependency check here would let one database blip restart every
# container at once.
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD curl -fsS "http://localhost:${ZENITH_API_PORT:-8000}/health/live" \
        || curl -fsS "http://localhost:${ZENITH_HEALTH_PORT:-8001}/health/live" \
        || exit 1

ENTRYPOINT ["/usr/bin/tini", "--", "python", "-m", "zenith"]
CMD ["serve"]
