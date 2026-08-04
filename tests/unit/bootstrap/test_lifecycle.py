"""The lifecycle: readiness gating and the shutdown sequence.

These tests are the reason rolling deploys are safe. Each asserts one property that,
missing, produces a specific class of deploy-time error.
"""

from __future__ import annotations

import asyncio

from zenith.bootstrap.lifecycle import Lifecycle


class TestReadinessGating:
    def test_not_accepting_traffic_before_startup(self) -> None:
        assert not Lifecycle().accepting_traffic

    def test_accepting_traffic_once_started(self) -> None:
        lifecycle = Lifecycle()
        lifecycle.mark_started()
        assert lifecycle.accepting_traffic
        assert lifecycle.startup_complete

    def test_traffic_stops_the_instant_a_stop_is_requested(self) -> None:
        """Before any draining. If readiness stayed green while the process drains,
        the proxy would keep routing to a container that has stopped accepting work,
        and a clean deploy would produce a burst of 502s."""
        lifecycle = Lifecycle()
        lifecycle.mark_started()

        lifecycle.request_stop()

        assert not lifecycle.accepting_traffic
        assert lifecycle.shutting_down
        assert lifecycle.startup_complete  # still true — it did start

    def test_repeated_stop_requests_are_harmless(self) -> None:
        lifecycle = Lifecycle()
        lifecycle.mark_started()
        lifecycle.request_stop()
        lifecycle.request_stop()
        assert lifecycle.shutting_down


class TestShutdownHooks:
    async def test_hooks_run_in_reverse_registration_order(self) -> None:
        """Teardown unwinds construction: Redis closes before the engine it was built
        after, not the other way round."""
        order: list[str] = []
        lifecycle = Lifecycle(grace_s=5.0)

        async def record(name: str) -> None:
            order.append(name)

        lifecycle.on_shutdown("database", lambda: record("database"))
        lifecycle.on_shutdown("redis", lambda: record("redis"))
        lifecycle.on_shutdown("health-server", lambda: record("health-server"))

        await lifecycle.shutdown()

        assert order == ["health-server", "redis", "database"]

    async def test_a_failing_hook_does_not_strand_the_others(self) -> None:
        completed: list[str] = []
        lifecycle = Lifecycle(grace_s=5.0)

        async def ok() -> None:
            completed.append("ok")

        async def boom() -> None:
            msg = "cleanup failed"
            raise RuntimeError(msg)

        lifecycle.on_shutdown("first", ok)
        lifecycle.on_shutdown("broken", boom)

        await lifecycle.shutdown()

        assert completed == ["ok"]

    async def test_a_hanging_hook_is_abandoned_at_the_deadline(self) -> None:
        """An unbounded drain is not graceful — it is a hung deploy that gets
        SIGKILLed anyway, except later and with less information."""
        completed: list[str] = []
        lifecycle = Lifecycle(grace_s=0.2)

        async def hangs() -> None:
            await asyncio.sleep(30)

        async def quick() -> None:
            completed.append("quick")

        lifecycle.on_shutdown("quick", quick)
        lifecycle.on_shutdown("hangs", hangs)

        await asyncio.wait_for(lifecycle.shutdown(), timeout=5)

        assert completed == []  # the grace period was spent on the hanging hook

    async def test_shutdown_is_idempotent(self) -> None:
        calls: list[str] = []
        lifecycle = Lifecycle(grace_s=5.0)

        async def hook() -> None:
            calls.append("x")

        lifecycle.on_shutdown("hook", hook)
        await lifecycle.shutdown()
        await lifecycle.shutdown()

        assert calls == ["x"]


class TestInterruptibleSleep:
    async def test_sleep_returns_false_when_the_interval_elapses(self) -> None:
        assert await Lifecycle().sleep(0.01) is False

    async def test_sleep_wakes_early_on_stop(self) -> None:
        """Otherwise shutdown latency equals the poll interval, and the deploy waits."""
        lifecycle = Lifecycle()

        async def stop_soon() -> None:
            await asyncio.sleep(0.01)
            lifecycle.request_stop()

        task = asyncio.create_task(stop_soon())
        woke_early = await asyncio.wait_for(lifecycle.sleep(30), timeout=5)
        await task

        assert woke_early is True
