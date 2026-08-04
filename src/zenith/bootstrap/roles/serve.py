"""The `serve` role: everything in one process."""

from __future__ import annotations

import asyncio

from zenith.bootstrap.container import build_container
from zenith.bootstrap.roles import Role
from zenith.interfaces.serve import CombinedRunner
from zenith.shared.config.settings import Settings


def run(settings: Settings) -> int:
    container = build_container(settings, Role.SERVE)
    asyncio.run(CombinedRunner(container).run())
    return 0
