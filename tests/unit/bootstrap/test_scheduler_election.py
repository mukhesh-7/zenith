"""Scheduler leader election.

The property under test is the one that makes the scheduler safe to run with more than
one replica: **only the lease holder does leader work, and it stops the instant the
lease is gone.** Everything else about the scheduler is scaffolding.
"""

from __future__ import annotations

import asyncio
from typing import Any

from tests.fakes.leases import FakeLease
from zenith.bootstrap.lifecycle import Lifecycle
from zenith.bootstrap.roles import Role
from zenith.interfaces.scheduler.runner import SchedulerLoop


def _loop(container: Any, lease: FakeLease) -> SchedulerLoop:
    loop = SchedulerLoop.__new__(SchedulerLoop)
    loop._container = container  # noqa: SLF001
    loop._lease = lease  # noqa: SLF001
    loop._renew_interval = 0.01  # noqa: SLF001
    return loop


class TestLeadership:
    async def test_the_holder_ticks(self, make_container: Any) -> None:
        lease = FakeLease()
        lifecycle = Lifecycle(grace_s=1.0)
        container = make_container(role=Role.SCHEDULER, lifecycle=lifecycle)
        runner = _loop(container, lease)

        ticks = 0

        async def counting_tick() -> None:
            nonlocal ticks
            ticks += 1
            if ticks >= 3:
                lifecycle.request_stop()

        runner.tick = counting_tick  # type: ignore[method-assign]
        await asyncio.wait_for(runner.run(), timeout=5)

        assert lease.acquire_count == 1
        assert ticks >= 3

    async def test_a_follower_never_ticks(self, make_container: Any) -> None:
        """The whole point. Two schedulers must not both fire the same trigger."""
        lease = FakeLease(acquirable=False)
        lifecycle = Lifecycle(grace_s=1.0)
        container = make_container(role=Role.SCHEDULER, lifecycle=lifecycle)
        runner = _loop(container, lease)

        ticked = False

        async def never() -> None:
            nonlocal ticked
            ticked = True

        runner.tick = never  # type: ignore[method-assign]

        async def stop_soon() -> None:
            await asyncio.sleep(0.05)
            lifecycle.request_stop()

        stopper = asyncio.create_task(stop_soon())
        await asyncio.wait_for(runner.run(), timeout=5)
        await stopper

        assert not ticked
        assert lease.acquire_count >= 1

    async def test_a_lost_lease_demotes_immediately(self, make_container: Any) -> None:
        """A leader that pauses past its TTL must not carry on as though it were still
        the leader while a new one is also running."""
        lease = FakeLease(renewals_before_loss=2)
        lifecycle = Lifecycle(grace_s=1.0)
        container = make_container(role=Role.SCHEDULER, lifecycle=lifecycle)
        runner = _loop(container, lease)

        ticks = 0

        async def counting_tick() -> None:
            nonlocal ticks
            ticks += 1

        runner.tick = counting_tick  # type: ignore[method-assign]
        await asyncio.wait_for(runner._lead(), timeout=5)  # noqa: SLF001

        # Two renewals succeeded, the third raised — so at most two ticks ran, and
        # `_lead` returned rather than continuing.
        assert ticks <= 2
        assert not lease.held

    async def test_stopping_wins_over_renewing(self, make_container: Any) -> None:
        lease = FakeLease()
        lifecycle = Lifecycle(grace_s=1.0)
        container = make_container(role=Role.SCHEDULER, lifecycle=lifecycle)
        runner = _loop(container, lease)

        lifecycle.request_stop()
        await asyncio.wait_for(runner.run(), timeout=5)

        assert lease.renew_count == 0


class TestContainerWiring:
    def test_only_the_scheduler_gets_a_lease(self, settings: Any, make_container: Any) -> None:
        """A worker asking for one is a wiring bug, and says so."""
        container = make_container(role=Role.WORKER)
        assert container.scheduler_lease is None

        try:
            container.require_lease()
        except RuntimeError as exc:
            assert "scheduler lease" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("expected a RuntimeError")
