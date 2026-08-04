"""Lease port: a time-bounded claim that must be renewed to survive."""

from __future__ import annotations

from typing import Protocol


class LeaseLostError(RuntimeError):
    """The claim is no longer ours. The holder must stop leader work immediately."""


class Lease(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def held(self) -> bool: ...

    async def acquire(self) -> bool: ...

    async def renew(self) -> None: ...

    async def release(self) -> None: ...
