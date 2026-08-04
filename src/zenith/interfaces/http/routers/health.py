"""Health endpoints.

Liveness depends on nothing. A database check there means the next blip declares every
container dead at once, restarts the fleet, and the restart storm keeps the database
from recovering.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status

from zenith.interfaces.http.dependencies import ContainerDep, LifecycleDep, ProbesDep
from zenith.shared.kernel.health import HealthReport, HealthStatus, check_all
from zenith.shared.observability.metrics import (
    DEPENDENCY_CHECK_DURATION,
    DEPENDENCY_UP,
    PROCESS_READY,
)

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", summary="Is the process executing?")
async def live() -> dict[str, str]:
    return {"status": HealthStatus.OK.value}


@router.get("/startup", summary="Has initialisation finished?")
async def startup(lifecycle: LifecycleDep, response: Response) -> dict[str, Any]:
    """Separate from readiness so a slow start extends the startup grace rather than
    counting as a readiness failure."""
    complete = lifecycle.startup_complete
    if not complete:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": HealthStatus.OK.value if complete else HealthStatus.FAILED.value,
        "startup_complete": complete,
    }


@router.get("/ready", summary="Can this process serve traffic?")
async def ready(
    container: ContainerDep,
    lifecycle: LifecycleDep,
    probes: ProbesDep,
    response: Response,
) -> dict[str, Any]:
    role = container.role.value
    if not lifecycle.accepting_traffic:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        PROCESS_READY.labels(role=role).set(0)
        return {
            "status": HealthStatus.FAILED.value,
            "reason": "shutting_down" if lifecycle.shutting_down else "starting_up",
        }

    report = await check_all(probes)
    _record(report)

    if not report.is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    PROCESS_READY.labels(role=role).set(1 if report.is_ready else 0)

    return {
        "status": report.status.value,
        "dependencies": {dep.name: dep.status.value for dep in report.dependencies},
    }


@router.get("/dependencies", summary="Per-dependency detail")
async def dependencies(probes: ProbesDep) -> dict[str, Any]:
    """Always 200: this reports, it does not gate."""
    report = await check_all(probes)
    _record(report)
    return {
        "status": report.status.value,
        "dependencies": [
            {
                "name": dep.name,
                "status": dep.status.value,
                "latency_ms": dep.latency_ms,
                "required": dep.required,
                "detail": dep.detail,
            }
            for dep in report.dependencies
        ],
    }


def _record(report: HealthReport) -> None:
    for dep in report.dependencies:
        DEPENDENCY_UP.labels(dependency=dep.name).set(1 if dep.status is HealthStatus.OK else 0)
        if dep.latency_ms is not None:
            DEPENDENCY_CHECK_DURATION.labels(dependency=dep.name).observe(dep.latency_ms / 1000)
