"""The `scheduler` role."""

from __future__ import annotations

import asyncio

from zenith.bootstrap.container import build_container
from zenith.bootstrap.roles import Role
from zenith.interfaces.scheduler.runner import SchedulerRunner
from zenith.shared.config.settings import Settings


def run(settings: Settings) -> int:
    container = build_container(settings, Role.SCHEDULER)
    asyncio.run(SchedulerRunner(container).run())
    return 0
