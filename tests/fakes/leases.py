"""An in-memory lease.

Its existence is the point of moving the `Lease` protocol into the kernel: leader
election — the logic that decides whether a second scheduler can fire the same trigger
— is now testable without Redis, without a container, and without waiting out a TTL.
"""

from __future__ import annotations

from zenith.shared.kernel.leases import LeaseLostError


class FakeLease:
    """A lease whose outcomes the test dictates."""

    def __init__(
        self,
        key: str = "test:lease",
        *,
        acquirable: bool = True,
        renewals_before_loss: int | None = None,
    ) -> None:
        """
        Args:
            key: Lease name.
            acquirable: Whether `acquire` succeeds.
            renewals_before_loss: Raise `LeaseLostError` on the renewal after this many
                successful ones. None means renewal always succeeds.
        """
        self._key = key
        self._acquirable = acquirable
        self._renewals_before_loss = renewals_before_loss
        self._held = False

        self.acquire_count = 0
        self.renew_count = 0
        self.release_count = 0

    @property
    def key(self) -> str:
        return self._key

    @property
    def held(self) -> bool:
        return self._held

    async def acquire(self) -> bool:
        self.acquire_count += 1
        self._held = self._acquirable
        return self._held

    async def renew(self) -> None:
        self.renew_count += 1
        if self._renewals_before_loss is not None and self.renew_count > self._renewals_before_loss:
            self._held = False
            msg = "lease taken by another owner"
            raise LeaseLostError(msg)

    async def release(self) -> None:
        self.release_count += 1
        self._held = False
