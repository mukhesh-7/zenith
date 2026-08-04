"""The `admin` role."""

from __future__ import annotations

import asyncio
import sys

from zenith.bootstrap.container import build_container
from zenith.bootstrap.roles import Role
from zenith.interfaces.cli.commands.diagnostics import diagnose
from zenith.shared.config.settings import Settings

USAGE = "usage: zenith admin diagnose"


def run(settings: Settings, argv: list[str] | None = None) -> int:
    args = argv or ["diagnose"]
    container = build_container(settings, Role.ADMIN)

    match args:
        case ["diagnose"]:
            return asyncio.run(diagnose(container))
        case _:
            sys.stderr.write(f"unknown admin command: {' '.join(args)}\n{USAGE}\n")
            return 2
