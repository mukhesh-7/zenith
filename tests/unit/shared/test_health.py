"""Health aggregation."""

from __future__ import annotations

from tests.fakes.probes import ExplodingProbe, FakeProbe
from zenith.shared.kernel.health import (
    DependencyHealth,
    HealthStatus,
    aggregate,
    check_all,
)


class TestAggregate:
    def test_no_dependencies_is_ok(self) -> None:
        assert aggregate([]).status is HealthStatus.OK

    def test_all_ok_is_ok(self) -> None:
        report = aggregate(
            [
                DependencyHealth.ok("postgres", 1.0),
                DependencyHealth.ok("redis", 0.5),
            ]
        )
        assert report.status is HealthStatus.OK
        assert report.is_ready

    def test_a_failed_required_dependency_fails_the_process(self) -> None:
        report = aggregate(
            [
                DependencyHealth.ok("postgres", 1.0),
                DependencyHealth.failed("redis", "connection refused"),
            ]
        )
        assert report.status is HealthStatus.FAILED
        assert not report.is_ready

    def test_a_failed_optional_dependency_only_degrades(self) -> None:
        """Degraded means worse, but working — it stays in the load balancer.

        Removing every degraded replica during a partial outage is how a partial
        outage becomes a total one.
        """
        report = aggregate(
            [
                DependencyHealth.ok("postgres", 1.0),
                DependencyHealth.failed("otel", "unreachable", required=False),
            ]
        )
        assert report.status is HealthStatus.DEGRADED
        assert report.is_ready

    def test_degraded_does_not_mask_a_later_failure(self) -> None:
        report = aggregate(
            [
                DependencyHealth("cache", HealthStatus.DEGRADED),
                DependencyHealth.failed("postgres", "gone"),
            ]
        )
        assert report.status is HealthStatus.FAILED


class TestCheckAll:
    async def test_no_probes_is_ok(self) -> None:
        assert (await check_all([])).status is HealthStatus.OK

    async def test_every_probe_runs(self) -> None:
        probes = [FakeProbe("postgres"), FakeProbe("redis"), FakeProbe("object-storage")]
        report = await check_all(probes)

        assert report.status is HealthStatus.OK
        assert len(report.dependencies) == 3
        assert all(probe.call_count == 1 for probe in probes)

    async def test_a_probe_that_raises_becomes_a_failed_dependency(self) -> None:
        """A misbehaving probe must not take the readiness endpoint down with it.

        A 500 from /health/ready hides the status of every other dependency, which is
        the opposite of what the endpoint exists for.
        """
        report = await check_all([FakeProbe("postgres"), ExplodingProbe("redis")])

        assert report.status is HealthStatus.FAILED
        failed = next(d for d in report.dependencies if d.name == "redis")
        assert failed.status is HealthStatus.FAILED
        assert failed.detail is not None
        assert "RuntimeError" in failed.detail

        healthy = next(d for d in report.dependencies if d.name == "postgres")
        assert healthy.status is HealthStatus.OK

    async def test_results_keep_probe_order(self) -> None:
        report = await check_all([FakeProbe("a"), FakeProbe("b"), FakeProbe("c")])
        assert [dep.name for dep in report.dependencies] == ["a", "b", "c"]


class TestHealthStatus:
    def test_only_failed_stops_serving(self) -> None:
        assert HealthStatus.OK.is_serving
        assert HealthStatus.DEGRADED.is_serving
        assert not HealthStatus.FAILED.is_serving
