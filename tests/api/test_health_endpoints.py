"""The health endpoints, over real HTTP, with fake dependencies.

No database, no Redis, no container runtime. That this is possible is the architecture
working: the HTTP surface depends on a `HealthProbe` protocol, so a test substitutes
one and exercises the whole request path in milliseconds.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.fakes.probes import FakeProbe
from zenith.bootstrap.lifecycle import Lifecycle
from zenith.interfaces.http.app import create_app, create_health_app
from zenith.shared.kernel.health import HealthStatus


@pytest.fixture
def client(make_container: Any) -> Iterator[TestClient]:
    """A client over an app wired with two healthy fake dependencies."""
    container = make_container(FakeProbe("postgres"), FakeProbe("redis"))
    with TestClient(create_app(container)) as test_client:
        yield test_client


class TestLiveness:
    def test_liveness_is_green(self, client: TestClient) -> None:
        response = client.get("/health/live")
        assert response.status_code == 200
        assert response.json()["status"] == HealthStatus.OK.value

    def test_liveness_ignores_a_dead_dependency(self, make_container: Any) -> None:
        """The mistake this prevents: a database blip declares every container dead at
        the same instant, the whole fleet restarts, and a brief outage becomes a total
        one — while the restart storm keeps the database from recovering."""
        container = make_container(
            FakeProbe("postgres", status=HealthStatus.FAILED, detail="connection refused")
        )
        with TestClient(create_app(container)) as client:
            assert client.get("/health/live").status_code == 200
            assert client.get("/health/ready").status_code == 503


class TestReadiness:
    def test_ready_when_everything_is_up(self, client: TestClient) -> None:
        response = client.get("/health/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == HealthStatus.OK.value
        assert body["dependencies"] == {"postgres": "ok", "redis": "ok"}

    def test_not_ready_when_a_required_dependency_is_down(self, make_container: Any) -> None:
        container = make_container(
            FakeProbe("postgres"),
            FakeProbe("redis", status=HealthStatus.FAILED, detail="connection refused"),
        )
        with TestClient(create_app(container)) as client:
            response = client.get("/health/ready")
            assert response.status_code == 503
            assert response.json()["status"] == HealthStatus.FAILED.value

    def test_ready_but_degraded_stays_in_the_load_balancer(self, make_container: Any) -> None:
        container = make_container(
            FakeProbe("postgres"),
            FakeProbe("otel", status=HealthStatus.FAILED, required=False),
        )
        with TestClient(create_app(container)) as client:
            response = client.get("/health/ready")
            assert response.status_code == 200
            assert response.json()["status"] == HealthStatus.DEGRADED.value

    def test_not_ready_before_startup_completes(self, make_container: Any) -> None:
        container = make_container(FakeProbe("postgres"), started=False)
        app = create_app(container)
        # Bypass the lifespan, which would mark startup complete.
        client = TestClient(app)
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["reason"] == "starting_up"

    def test_not_ready_the_instant_a_stop_is_requested(self, make_container: Any) -> None:
        """Readiness goes red before draining starts, so the proxy stops routing here
        while in-flight requests finish."""
        lifecycle = Lifecycle(grace_s=1.0)
        container = make_container(FakeProbe("postgres"), lifecycle=lifecycle)

        with TestClient(create_app(container)) as client:
            assert client.get("/health/ready").status_code == 200

            lifecycle.request_stop()

            response = client.get("/health/ready")
            assert response.status_code == 503
            assert response.json()["reason"] == "shutting_down"


class TestStartup:
    def test_startup_reports_complete_after_the_lifespan_runs(self, client: TestClient) -> None:
        response = client.get("/health/startup")
        assert response.status_code == 200
        assert response.json()["startup_complete"] is True

    def test_startup_is_503_while_initialising(self, make_container: Any) -> None:
        container = make_container(FakeProbe("postgres"), started=False)
        response = TestClient(create_app(container)).get("/health/startup")
        assert response.status_code == 503
        assert response.json()["startup_complete"] is False


class TestDependencies:
    def test_detail_is_always_200(self, make_container: Any) -> None:
        """It reports; it does not gate. An operator asking what is wrong should not
        have to read a status code to learn the answer is in the body."""
        container = make_container(
            FakeProbe("postgres"),
            FakeProbe("redis", status=HealthStatus.FAILED, detail="connection refused"),
        )
        with TestClient(create_app(container)) as client:
            response = client.get("/health/dependencies")
            assert response.status_code == 200

            body = response.json()
            assert body["status"] == HealthStatus.FAILED.value

            by_name = {dep["name"]: dep for dep in body["dependencies"]}
            assert by_name["redis"]["detail"] == "connection refused"
            assert by_name["postgres"]["latency_ms"] is not None


class TestCorrelationId:
    def test_a_correlation_id_is_always_returned(self, client: TestClient) -> None:
        response = client.get("/health/live")
        assert response.headers["X-Correlation-ID"]

    def test_an_inbound_id_is_adopted(self, client: TestClient) -> None:
        """So a trace spans process boundaries instead of restarting at each hop."""
        response = client.get("/health/live", headers={"X-Correlation-ID": "caller-abc-123"})
        assert response.headers["X-Correlation-ID"] == "caller-abc-123"

    def test_a_hostile_inbound_id_is_sanitised(self, client: TestClient) -> None:
        """An unvalidated id is a log injection vector, and log injection is how an
        audit trail stops being evidence."""
        response = client.get(
            "/health/live",
            headers={"X-Correlation-ID": 'evil"\n{"level":"error","event":"fake"}'},
        )
        returned = response.headers["X-Correlation-ID"]
        assert "\n" not in returned
        assert '"' not in returned
        assert returned.startswith("evil")

    def test_an_overlong_id_is_truncated(self, client: TestClient) -> None:
        response = client.get("/health/live", headers={"X-Correlation-ID": "a" * 500})
        assert len(response.headers["X-Correlation-ID"]) == 64

    def test_each_request_gets_its_own_id(self, client: TestClient) -> None:
        first = client.get("/health/live").headers["X-Correlation-ID"]
        second = client.get("/health/live").headers["X-Correlation-ID"]
        assert first != second


class TestMetrics:
    def test_metrics_are_exposed(self, client: TestClient) -> None:
        response = client.get("/metrics")
        assert response.status_code == 200
        assert "zenith_process_info" in response.text

    def test_requests_are_counted(self, client: TestClient) -> None:
        client.get("/health/live")
        assert "zenith_http_requests_total" in client.get("/metrics").text

    def test_metrics_are_absent_from_the_api_contract(self, client: TestClient) -> None:
        """It is an operational surface, not part of the published API."""
        assert "/metrics" not in client.get("/openapi.json").json()["paths"]


class TestErrorResponses:
    def test_an_unknown_route_is_a_404_not_a_500(self, client: TestClient) -> None:
        assert client.get("/does-not-exist").status_code == 404


class TestHealthApp:
    def test_workers_serve_the_same_checks(self, make_container: Any) -> None:
        container = make_container(FakeProbe("postgres"), FakeProbe("redis"))
        with TestClient(create_health_app(container)) as client:
            assert client.get("/health/live").status_code == 200
            assert client.get("/health/ready").status_code == 200
            assert client.get("/metrics").status_code == 200

    def test_the_health_app_publishes_no_openapi_document(self, make_container: Any) -> None:
        container = make_container(FakeProbe("postgres"))
        with TestClient(create_health_app(container)) as client:
            assert client.get("/openapi.json").status_code == 404
