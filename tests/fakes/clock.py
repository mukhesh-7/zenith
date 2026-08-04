"""A controllable clock."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


class FrozenClock:
    """A `Clock` that returns whatever it was told to.

    Satisfies the `Clock` protocol structurally — no inheritance, no registration. That
    is the whole benefit of `Protocol` ports: a test double is any object with the
    right shape.
    """

    def __init__(self, instant: datetime | None = None) -> None:
        self._now = instant or datetime(2026, 1, 1, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> datetime:
        """Move time forward. Returns the new instant."""
        self._now += timedelta(seconds=seconds)
        return self._now

    def set(self, instant: datetime) -> None:
        self._now = instant
