"""Combined runner: HTTP API, scheduler, and workers in one process.

This is what the single-container deployment runs. The roles stay separable — each is
still its own entrypoint for scaling out — but at one-host volumes running them as
tasks on one event loop costs less than seven containers and behaves identically,
because none of them talk to each other except through Postgres and Redis.
"""

from __future__ import annotations

import asyncio

from zenith import __version__
from zenith.bootstrap.container import Container
from zenith.bootstrap.roles import WorkerKind
from zenith.interfaces.http.app import create_app
from zenith.interfaces.http.server import BackgroundServer
from zenith.interfaces.scheduler.runner import SchedulerLoop
from zenith.interfaces.workers.runner import WorkerRunner
from zenith.shared.kernel.health import check_all
from zenith.shared.observability.logging import get_logger
from zenith.shared.observability.metrics import PROCESS_INFO

_log = get_logger(__name__)


class CombinedRunner:
    def __init__(
        self, container: Container, *, kinds: tuple[WorkerKind, ...] | None = None
    ) -> None:
        self._container = container
        self._kinds = kinds if kinds is not None else tuple(WorkerKind)
        settings = container.settings
        self._api = BackgroundServer(
            create_app(container, manage_lifecycle=False),
            host=settings.api.host,
            port=settings.api.port,
            name="api",
        )

    async def run(self) -> None:
        container = self._container
        lifecycle = container.lifecycle
        settings = container.settings

        lifecycle.install_signal_handlers()

        PROCESS_INFO.labels(
            version=__version__,
            role=container.role.value,
            env=settings.runtime.env.value,
        ).set(1)
        _log.info("boot.configuration", **settings.describe())

        report = await check_all(container.probes)
        _log.info(
            "boot.dependencies",
            status=report.status.value,
            dependencies={dep.name: dep.status.value for dep in report.dependencies},
        )

        await self._api.start()
        lifecycle.on_shutdown("api", self._api.stop)

        scheduler = SchedulerLoop(container)
        lifecycle.on_shutdown("scheduler-lease", scheduler.release)

        workers = [WorkerRunner(container, kind) for kind in self._kinds]

        lifecycle.mark_started()
        _log.info(
            "serve.started",
            api_port=settings.api.port,
            workers=[kind.value for kind in self._kinds],
        )

        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(scheduler.run(), name="scheduler")
            for worker in workers:
                tasks.create_task(worker.consume(), name=f"worker-{worker.kind.value}")
            tasks.create_task(lifecycle.wait_for_stop(), name="stop")

        await lifecycle.shutdown()
        _log.info("serve.stopped")
