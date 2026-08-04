"""Worker supervisor.

A worker's lifetime is the same whichever queue it consumes; only `consume` differs.
"""

from __future__ import annotations

from zenith.bootstrap.container import Container
from zenith.bootstrap.roles import WorkerKind
from zenith.interfaces.http.server import health_server
from zenith.shared.observability import logging as obs_logging
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


class WorkerRunner:
    def __init__(self, container: Container, kind: WorkerKind) -> None:
        self._container = container
        self._kind = kind
        self._health = health_server(container)

    @property
    def kind(self) -> WorkerKind:
        return self._kind

    async def run(self) -> None:
        lifecycle = self._container.lifecycle
        lifecycle.install_signal_handlers()

        obs_logging.bind(worker_kind=self._kind.value)
        await self._health.start()
        lifecycle.on_shutdown("health-server", self._health.stop)
        lifecycle.mark_started()

        try:
            await self.consume()
        finally:
            await lifecycle.shutdown()
            _log.info("worker.stopped", kind=self._kind.value)

    async def consume(self) -> None:
        await self._container.lifecycle.wait_for_stop()
