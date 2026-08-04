"""Scheduler leader election.

Every replica runs the same loop: take the lease and lead, or stand by and retry.
Running several is safe and is how leadership survives a host failure.

A failed renewal demotes immediately. Otherwise a leader that paused past its TTL
would wake and keep firing triggers while a new leader fires them too.
"""

from __future__ import annotations

from zenith.bootstrap.container import Container
from zenith.interfaces.http.server import health_server
from zenith.shared.kernel.leases import LeaseLostError
from zenith.shared.observability import logging as obs_logging
from zenith.shared.observability.context import correlation_scope
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


class SchedulerLoop:
    """Leader election and the tick loop, without process supervision."""

    def __init__(self, container: Container) -> None:
        self._container = container
        self._renew_interval = float(container.settings.worker.scheduler_lease_renew_s)
        self._lease = container.require_lease()

    async def run(self) -> None:
        lifecycle = self._container.lifecycle
        while not lifecycle.shutting_down:
            if await self._lease.acquire():
                await self._lead()
            elif await lifecycle.sleep(self._renew_interval):
                return

    async def _lead(self) -> None:
        lifecycle = self._container.lifecycle
        _log.info("scheduler.leader")

        while not lifecycle.shutting_down:
            if await lifecycle.sleep(self._renew_interval):
                return
            try:
                await self._lease.renew()
            except LeaseLostError:
                _log.warning("scheduler.demoted")
                return
            await self.tick()

    async def release(self) -> None:
        await self._lease.release()

    async def tick(self) -> None:
        """One scheduling pass, run only while this process holds the lease.

        Each job gets its own correlation id: a trigger is a pipeline entry point, and
        everything produced downstream is stamped with it.
        """
        with correlation_scope():
            _log.debug("scheduler.tick")


class SchedulerRunner:
    def __init__(self, container: Container) -> None:
        self._container = container
        self._loop = SchedulerLoop(container)
        self._health = health_server(container)

    async def run(self) -> None:
        lifecycle = self._container.lifecycle
        lifecycle.install_signal_handlers()

        obs_logging.bind(role="scheduler")
        await self._health.start()
        lifecycle.on_shutdown("health-server", self._health.stop)
        lifecycle.on_shutdown("scheduler-lease", self._loop.release)
        lifecycle.mark_started()

        try:
            await self._loop.run()
        finally:
            await lifecycle.shutdown()
            _log.info("scheduler.stopped")
