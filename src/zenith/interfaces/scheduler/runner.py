"""Scheduler leader election.

Every replica runs the same loop: take the lease and lead, or stand by and retry.
Running several is safe and is how leadership survives a host failure.

A failed renewal demotes immediately. Otherwise a leader that paused past its TTL
would wake and keep firing triggers while a new leader fires them too.
"""

from __future__ import annotations

from datetime import datetime

from zenith.bootstrap.container import Container
from zenith.interfaces.http.server import health_server
from zenith.interfaces.pipeline import DiscoveryPipeline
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
        self._clock = container.clock
        # When the source was last polled, keyed by source id. In-process only: the
        # scheduler is a leader-elected singleton, so there is exactly one of these, and
        # a failover re-polling one cycle early is cheaper than a table to prevent it.
        self._last_polled: dict[str, datetime] = {}

        self._pipeline: DiscoveryPipeline | None = None
        settings = container.settings
        if settings.discovery.autopoll and container.discovery and container.catalog:
            self._pipeline = DiscoveryPipeline(
                discovery=container.discovery,
                catalog=container.catalog,
                clock=container.clock,
                delivery=container.delivery,
                max_notifications=settings.delivery.max_per_cycle,
            )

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
            if self._pipeline is None:
                return
            await self._poll_due_sources()

    async def _poll_due_sources(self) -> None:
        """Poll each source no more often than the cadence it declares.

        The tick fires on the lease renewal interval, which is far shorter than any
        source's cadence — so the schedule lives here rather than in the loop timing,
        and a source is polled when *it* says it is due, not when the lease happens to
        renew.
        """
        pipeline = self._pipeline
        if pipeline is None:  # pragma: no cover — guarded by the caller
            return

        now = self._clock.now()
        for source in self._container.require_discovery().sources():
            if not source.enabled:
                continue
            last = self._last_polled.get(source.source_id)
            if last is not None and (now - last).total_seconds() < source.poll_interval_s:
                continue

            self._last_polled[source.source_id] = now
            result = await pipeline.run(
                source_id=source.source_id,
                limit=self._container.settings.discovery.page_size,
            )
            _log.info(
                "scheduler.poll",
                source=source.source_id,
                summary=result.summary(),
                ok=result.ok,
            )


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
