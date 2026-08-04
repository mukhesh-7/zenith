"""Health probe fakes."""

from __future__ import annotations

from zenith.shared.kernel.health import DependencyHealth, HealthStatus


class FakeProbe:
    """A probe that reports whatever the test asked for."""

    def __init__(
        self,
        name: str,
        *,
        status: HealthStatus = HealthStatus.OK,
        latency_ms: float = 1.0,
        required: bool = True,
        detail: str | None = None,
    ) -> None:
        self._name = name
        self._status = status
        self._latency_ms = latency_ms
        self._required = required
        self._detail = detail
        self.call_count = 0

    @property
    def name(self) -> str:
        return self._name

    async def check(self) -> DependencyHealth:
        self.call_count += 1
        return DependencyHealth(
            name=self._name,
            status=self._status,
            latency_ms=self._latency_ms,
            detail=self._detail,
            required=self._required,
        )


class ExplodingProbe:
    """A probe that violates the contract by raising.

    Exists so the aggregation path can be tested against a badly-written probe. The
    contract says probes report rather than raise; `check_all` must survive one that
    does not, because a probe that takes down the readiness endpoint hides the status
    of every other dependency.
    """

    def __init__(self, name: str = "exploding") -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    async def check(self) -> DependencyHealth:
        msg = "probe blew up"
        raise RuntimeError(msg)
