"""Prometheus metrics.

Label by route, connector, and role. Never by model id, report id, or correlation id.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from prometheus_client.openmetrics.exposition import CONTENT_TYPE_LATEST

# Private rather than the library default: test runs stay isolated and no library's
# collectors appear in our exposition without us choosing them.
REGISTRY = CollectorRegistry(auto_describe=True)

PROCESS_INFO = Gauge(
    "zenith_process_info",
    "Static process facts exposed as labels.",
    labelnames=("version", "role", "env"),
    registry=REGISTRY,
)

PROCESS_READY = Gauge(
    "zenith_process_ready",
    "1 when the process is ready to serve.",
    labelnames=("role",),
    registry=REGISTRY,
)

DEPENDENCY_UP = Gauge(
    "zenith_dependency_up",
    "1 when a backing dependency answered its probe.",
    labelnames=("dependency",),
    registry=REGISTRY,
)

DEPENDENCY_CHECK_DURATION = Histogram(
    "zenith_dependency_check_duration_seconds",
    "Dependency health probe duration.",
    labelnames=("dependency",),
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0),
    registry=REGISTRY,
)

HTTP_REQUESTS = Counter(
    "zenith_http_requests_total",
    "HTTP requests handled.",
    labelnames=("method", "route", "status"),
    registry=REGISTRY,
)

HTTP_REQUEST_DURATION = Histogram(
    "zenith_http_request_duration_seconds",
    "HTTP request duration.",
    labelnames=("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=REGISTRY,
)


def render() -> tuple[bytes, str]:
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
