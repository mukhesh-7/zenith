"""Health vocabulary.

The protocol lives here so driving adapters can depend on it without importing an
infrastructure adapter. Concrete probes sit beside the clients they check.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol


class HealthStatus(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    FAILED = "failed"

    @property
    def is_serving(self) -> bool:
        """Degraded stays in the load balancer; removing every degraded replica during
        a partial outage turns it into a total one."""
        return self is not HealthStatus.FAILED


@dataclass(frozen=True, slots=True)
class DependencyHealth:
    name: str
    status: HealthStatus
    latency_ms: float | None = None
    detail: str | None = None
    required: bool = True

    @classmethod
    def ok(cls, name: str, latency_ms: float, *, required: bool = True) -> DependencyHealth:
        return cls(name=name, status=HealthStatus.OK, latency_ms=latency_ms, required=required)

    @classmethod
    def failed(
        cls,
        name: str,
        detail: str,
        *,
        latency_ms: float | None = None,
        required: bool = True,
    ) -> DependencyHealth:
        return cls(
            name=name,
            status=HealthStatus.FAILED,
            latency_ms=latency_ms,
            detail=detail,
            required=required,
        )


@dataclass(frozen=True, slots=True)
class HealthReport:
    status: HealthStatus
    dependencies: tuple[DependencyHealth, ...] = field(default_factory=tuple)

    @property
    def is_ready(self) -> bool:
        return self.status.is_serving


class HealthProbe(Protocol):
    """A probe reports; it never raises. An unreachable dependency is a FAILED result."""

    @property
    def name(self) -> str: ...

    async def check(self) -> DependencyHealth: ...


async def check_all(probes: Sequence[HealthProbe]) -> HealthReport:
    """Run probes concurrently so readiness latency is the slowest probe, not their sum."""
    if not probes:
        return HealthReport(status=HealthStatus.OK)

    outcomes = await asyncio.gather(*(probe.check() for probe in probes), return_exceptions=True)

    results: list[DependencyHealth] = []
    for probe, outcome in zip(probes, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            results.append(
                DependencyHealth.failed(probe.name, detail=f"probe raised {type(outcome).__name__}")
            )
        else:
            results.append(outcome)
    return aggregate(results)


def aggregate(results: tuple[DependencyHealth, ...] | list[DependencyHealth]) -> HealthReport:
    results = tuple(results)
    status = HealthStatus.OK
    for result in results:
        if result.status is HealthStatus.FAILED:
            if result.required:
                return HealthReport(status=HealthStatus.FAILED, dependencies=results)
            status = HealthStatus.DEGRADED
        elif result.status is HealthStatus.DEGRADED:
            status = HealthStatus.DEGRADED
    return HealthReport(status=status, dependencies=results)
