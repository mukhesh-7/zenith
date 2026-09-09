"""The `admin` role.

Run to completion, not long-running: no signal handlers, no health server, no lease.
It does take a real object graph, so it closes it on the way out — an admin command
that leaves an asyncpg pool open exits on a warning instead of cleanly.
"""

from __future__ import annotations

import asyncio
import sys

from zenith.bootstrap.container import Container, build_container
from zenith.bootstrap.roles import Role
from zenith.interfaces.cli.console import console
from zenith.interfaces.cli.dispatch import CONSOLE_ONLY, execute, usage
from zenith.interfaces.cli.output import Writer
from zenith.shared.config.settings import Settings

EXIT_OK = 0
EXIT_USAGE = 2


def run(settings: Settings, argv: list[str] | None = None) -> int:
    args = list(argv) if argv else ["diagnose"]

    # Answered before anything is built: `admin help` must work on a machine that
    # cannot reach Postgres, which is exactly the machine someone is reading it on.
    if args[0] in ("help", "-h", "--help"):
        sys.stdout.write(usage())
        return EXIT_OK

    if args[0] in CONSOLE_ONLY:
        sys.stderr.write(f"`{args[0]}` only means something inside `zenith admin console`.\n")
        return EXIT_USAGE

    container = build_container(settings, Role.ADMIN)
    return asyncio.run(_run(container, args))


async def _run(container: Container, args: list[str]) -> int:
    writer = Writer()
    try:
        if args[0] == "console":
            return await console(container, args[1:], writer)
        return await execute(container, args, writer)
    finally:
        await container.lifecycle.shutdown()
