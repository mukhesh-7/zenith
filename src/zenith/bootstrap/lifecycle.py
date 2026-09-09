"""Startup, readiness, and graceful shutdown."""

from __future__ import annotations

import asyncio
import signal
from collections.abc import Awaitable, Callable
from datetime import datetime

from zenith.shared.kernel.clock import Clock, SystemClock
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

ShutdownHook = Callable[[], Awaitable[None]]


class Lifecycle:
    """Tracks process state and runs the shutdown sequence.

    On SIGTERM readiness fails immediately, before draining starts. Leaving it green
    while the process drains keeps the load balancer sending requests to a container
    that has stopped accepting work.
    """

    def __init__(self, *, grace_s: float = 30.0, clock: Clock | None = None) -> None:
        self._grace_s = grace_s
        self._clock: Clock = clock or SystemClock()
        self._startup_complete = False
        self._shutting_down = False
        self._started_at: datetime | None = None
        self._shutdown_hooks: list[tuple[str, ShutdownHook]] = []
        self._stop_requested = asyncio.Event()

    @property
    def startup_complete(self) -> bool:
        return self._startup_complete

    @property
    def started_at(self) -> datetime | None:
        """None until startup completes — a process that never became ready has no
        uptime worth reporting, and reporting one hides that fact."""
        return self._started_at

    @property
    def uptime_s(self) -> float | None:
        if self._started_at is None:
            return None
        return (self._clock.now() - self._started_at).total_seconds()

    @property
    def shutting_down(self) -> bool:
        return self._shutting_down

    @property
    def accepting_traffic(self) -> bool:
        return self._startup_complete and not self._shutting_down

    def mark_started(self) -> None:
        self._startup_complete = True
        self._started_at = self._clock.now()
        _log.info("lifecycle.started")

    def on_shutdown(self, name: str, hook: ShutdownHook) -> None:
        """Hooks run in reverse registration order, so resources tear down in the
        opposite order to construction."""
        self._shutdown_hooks.append((name, hook))

    def request_stop(self) -> None:
        if not self._shutting_down:
            self._shutting_down = True
            _log.info("lifecycle.shutdown.requested", grace_s=self._grace_s)
        self._stop_requested.set()

    async def wait_for_stop(self) -> None:
        await self._stop_requested.wait()

    async def sleep(self, seconds: float) -> bool:
        """Sleep, waking early on stop. Returns True if a stop was requested.

        A plain sleep makes shutdown latency equal to the poll interval.
        """
        try:
            await asyncio.wait_for(self._stop_requested.wait(), timeout=seconds)
        except TimeoutError:
            return False
        return True

    def install_signal_handlers(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, self.request_stop)
            except (NotImplementedError, RuntimeError):  # pragma: no cover
                _log.warning("lifecycle.signal_handler.unavailable", signal=sig.name)

    async def shutdown(self) -> None:
        """Run hooks within the grace period. A hook that overruns is abandoned: an
        unreleased pool is a smaller problem than a process that never exits."""
        self._shutting_down = True
        deadline = asyncio.get_running_loop().time() + self._grace_s

        for name, hook in reversed(self._shutdown_hooks):
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                _log.warning("lifecycle.shutdown.grace_exhausted", skipped=name)
                continue
            try:
                await asyncio.wait_for(hook(), timeout=remaining)
            except TimeoutError:
                _log.warning("lifecycle.shutdown.hook_timeout", hook=name)
            except Exception as exc:  # noqa: BLE001
                _log.warning("lifecycle.shutdown.hook_failed", hook=name, error=str(exc))

        self._shutdown_hooks.clear()
        _log.info("lifecycle.shutdown.complete")
