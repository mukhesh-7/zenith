"""Database health probes."""

from __future__ import annotations

import time
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from zenith.shared.kernel.health import DependencyHealth
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

_MAX_DETAIL_CHARS = 200


class DatabaseProbe:
    def __init__(self, engine: AsyncEngine, *, name: str = "postgres") -> None:
        self._engine = engine
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    async def check(self) -> DependencyHealth:
        started = time.monotonic()
        try:
            async with self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001
            elapsed = (time.monotonic() - started) * 1000
            _log.warning("health.database.failed", error=str(exc))
            return DependencyHealth.failed(
                self._name,
                detail=_safe_detail(exc),
                latency_ms=round(elapsed, 2),
            )
        return DependencyHealth.ok(self._name, round((time.monotonic() - started) * 1000, 2))


class MigrationProbe:
    """Checks the applied revision against this build's head.

    Applications never migrate on startup, so a container can be healthy against an
    unmigrated database, serve traffic, and fail on the first query touching a new
    column. A mismatch is a readiness failure, not an exception: during a rolling
    deploy the replica should stay out of the load balancer, not crash-loop.
    """

    def __init__(
        self,
        engine: AsyncEngine,
        *,
        alembic_ini: Path,
        name: str = "migrations",
    ) -> None:
        self._engine = engine
        self._alembic_ini = alembic_ini
        self._name = name
        self._expected: tuple[str, ...] | None = None

    @property
    def name(self) -> str:
        return self._name

    def expected_heads(self) -> tuple[str, ...]:
        if self._expected is None:
            config = Config(str(self._alembic_ini))
            config.set_main_option("script_location", str(self._alembic_ini.parent / "migrations"))
            self._expected = tuple(ScriptDirectory.from_config(config).get_heads())
        return self._expected

    async def check(self) -> DependencyHealth:
        started = time.monotonic()
        try:
            expected = set(self.expected_heads())
            async with self._engine.connect() as connection:
                result = await connection.execute(text("SELECT version_num FROM alembic_version"))
                applied = {row[0] for row in result}
        except Exception as exc:  # noqa: BLE001
            return DependencyHealth.failed(
                self._name,
                detail=f"alembic_version unreadable ({_safe_detail(exc)})",
                latency_ms=round((time.monotonic() - started) * 1000, 2),
            )

        elapsed = round((time.monotonic() - started) * 1000, 2)
        if applied != expected:
            return DependencyHealth.failed(
                self._name,
                detail=(
                    f"schema at {sorted(applied) or ['(none)']}, build expects {sorted(expected)}"
                ),
                latency_ms=elapsed,
            )
        return DependencyHealth.ok(self._name, elapsed)


def _safe_detail(exc: Exception) -> str:
    """Driver errors embed the connection string, and this detail is served over HTTP."""
    message = str(exc).split("\n", 1)[0]
    if len(message) > _MAX_DETAIL_CHARS:
        message = message[: _MAX_DETAIL_CHARS - 3] + "..."
    for marker in ("://", "password=", "@"):
        if marker in message:
            return type(exc).__name__
    return f"{type(exc).__name__}: {message}"
