"""The `migrate` role: run to completion, never part of application startup.

Migrating on boot means N replicas race on start, and a bad migration takes the
application down with it instead of leaving the previous release running.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config

from zenith.bootstrap.container import REPO_ROOT, build_container
from zenith.bootstrap.roles import Role
from zenith.platform.storage.object_store import ensure_buckets
from zenith.shared.config.settings import Settings
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


def alembic_config(settings: Settings, *, repo_root: Path = REPO_ROOT) -> Config:
    """The DSN is injected rather than read from alembic.ini, so no credential is
    written into a file in the repository."""
    config = Config(str(repo_root / "alembic.ini"))
    config.set_main_option("script_location", str(repo_root / "migrations"))
    config.set_main_option("sqlalchemy.url", settings.database.dsn)
    return config


def run(settings: Settings, argv: list[str] | None = None) -> int:
    args = argv or ["upgrade", "head"]
    config = alembic_config(settings)

    match args:
        case ["upgrade", revision]:
            command.upgrade(config, revision)
        case ["downgrade", revision]:
            # Reverse migrations on live data destroy information; production rolls
            # forward with a fix.
            if settings.runtime.env.is_deployed:
                _log.error("migrate.downgrade_refused", env=settings.runtime.env.value)
                return 2
            command.downgrade(config, revision)
        case ["current"]:
            command.current(config, verbose=True)
            return 0
        case ["history"]:
            command.history(config, verbose=True)
            return 0
        case _:
            _log.error("migrate.unknown_command", command=args)
            return 2

    _log.info("migrate.complete", command=args)

    container = build_container(settings, Role.MIGRATE)
    if container.object_store is not None:
        asyncio.run(ensure_buckets(container.object_store, settings.storage.buckets))

    return 0
