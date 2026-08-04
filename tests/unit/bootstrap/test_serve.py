"""The combined runner."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

import pytest

from tests.fakes.clock import FrozenClock
from tests.fakes.leases import FakeLease
from tests.fakes.probes import FakeProbe
from zenith.bootstrap.container import Container
from zenith.bootstrap.lifecycle import Lifecycle
from zenith.bootstrap.roles import Role, WorkerKind
from zenith.interfaces.serve import CombinedRunner
from zenith.shared.config.settings import Settings


def _free_port() -> int:
    """Ask the OS for an unused port; a fixed one collides with whatever is already
    listening on the developer's machine."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


@pytest.fixture
def serve_container(monkeypatch: pytest.MonkeyPatch) -> Container:
    monkeypatch.setenv("ZENITH_API_PORT", str(_free_port()))
    monkeypatch.setenv("ZENITH_HEALTH_PORT", str(_free_port()))
    return Container(
        settings=Settings(),
        role=Role.SERVE,
        clock=FrozenClock(),
        lifecycle=Lifecycle(grace_s=2.0),
        scheduler_lease=FakeLease(),
        probes=(FakeProbe("postgres"), FakeProbe("redis")),
    )


async def _run_briefly(runner: CombinedRunner, lifecycle: Lifecycle) -> None:
    async def stop_soon() -> None:
        await asyncio.sleep(0.2)
        lifecycle.request_stop()

    stopper = asyncio.create_task(stop_soon())
    await asyncio.wait_for(runner.run(), timeout=15)
    await stopper


class TestRoleWiring:
    def test_serve_holds_the_lease(self) -> None:
        assert Role.SERVE.needs_lease
        assert Role.SERVE.is_long_running

    def test_only_scheduling_roles_contend_for_leadership(self) -> None:
        """Two processes firing the same trigger is what the lease prevents."""
        assert not Role.API.needs_lease
        assert not Role.WORKER.needs_lease
        assert not Role.MIGRATE.needs_lease


class TestCombinedRunner:
    async def test_it_starts_and_stops_cleanly(self, serve_container: Container) -> None:
        runner = CombinedRunner(serve_container, kinds=(WorkerKind.INGEST,))
        await _run_briefly(runner, serve_container.lifecycle)

        assert serve_container.lifecycle.startup_complete
        assert serve_container.lifecycle.shutting_down

    async def test_the_lease_is_released_on_shutdown(self, serve_container: Container) -> None:
        """A restart hands leadership over in milliseconds instead of leaving the next
        process waiting out the full TTL."""
        lease: Any = serve_container.scheduler_lease
        runner = CombinedRunner(serve_container, kinds=())
        await _run_briefly(runner, serve_container.lifecycle)

        assert lease.release_count >= 1

    async def test_every_worker_kind_runs_by_default(self, serve_container: Container) -> None:
        runner = CombinedRunner(serve_container)
        await _run_briefly(runner, serve_container.lifecycle)

        assert serve_container.lifecycle.startup_complete
