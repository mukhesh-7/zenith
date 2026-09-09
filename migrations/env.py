"""Alembic environment.

Async, because the application driver is asyncpg; a second synchronous driver would
mean a second dependency and a second set of connection semantics.
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Importing each module's tables is what populates the metadata. Modules own their own
# schema (platform may not import modules, R6), so there is no single models module to
# import — the composition happens here, which is the one place allowed to know all of
# them. A new module's tables must be added to this list or autogenerate will silently
# propose dropping them.
from zenith.modules.catalog.infrastructure import tables as catalog_tables  # noqa: E402
from zenith.modules.delivery.infrastructure import tables as delivery_tables  # noqa: E402
from zenith.modules.discovery.infrastructure import tables as discovery_tables  # noqa: E402
from zenith.platform.db.base import Base  # noqa: E402

_ = (
    catalog_tables,
    delivery_tables,
    discovery_tables,
)  # imported for their side effect on the metadata

target_metadata = Base.metadata


def _database_url() -> str:
    """The DSN, injected by the migrator role or read from the environment.

    The environment fallback is what lets `alembic revision` and `alembic current` be
    run directly by a developer without going through the role entrypoint.
    """
    url = config.get_main_option("sqlalchemy.url", None)
    if url:
        return url
    env_url = os.environ.get("ZENITH_DB_DSN")
    if not env_url:
        msg = "No database URL. Set ZENITH_DB_DSN or run: python -m zenith migrate"
        raise RuntimeError(msg)
    return env_url


def run_migrations_offline() -> None:
    """Emit SQL instead of applying it, to review what a migration will do."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        # A failed migration leaves the preceding ones applied, which is what makes
        # roll-forward-with-a-fix workable.
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _database_url()

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
