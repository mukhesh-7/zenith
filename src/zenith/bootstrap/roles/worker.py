"""The `worker` role."""

from __future__ import annotations

import asyncio

from zenith.bootstrap.container import build_container
from zenith.bootstrap.roles import Role, WorkerKind
from zenith.interfaces.workers.runner import WorkerRunner
from zenith.shared.config.settings import Settings


def run(settings: Settings, kind: WorkerKind) -> int:
    container = build_container(settings, Role.WORKER)
    asyncio.run(WorkerRunner(container, kind).run())
    return 0
