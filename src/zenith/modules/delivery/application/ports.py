"""Delivery ports."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from zenith.modules.delivery.domain.entities import Channel, Notification


class MessageSender(Protocol):
    """One outbound channel.

    Raises on failure and returns nothing on success. Classification and the decision
    whether to retry belong to the caller — an adapter that decided for itself would
    make the retry policy differ per channel for no reason.
    """

    @property
    def channel(self) -> Channel: ...

    @property
    def configured(self) -> bool:
        """False when the operator has not supplied credentials for this channel.

        An unconfigured channel is skipped quietly rather than failing every cycle:
        nobody is required to use Discord.
        """
        ...

    async def send(self, *, title: str, body: str, url: str | None) -> None: ...


class NotificationRepository(Protocol):
    async def exists(self, idempotency_key: str) -> bool:
        """The duplicate guard. Checked before sending and enforced again by a unique
        constraint, because the check and the insert are not atomic across replicas."""
        ...

    async def add(self, notification: Notification) -> bool:
        """Returns False when the key already existed — meaning another process got
        there first and this one must not send."""
        ...

    async def update(self, notification: Notification) -> None: ...

    async def list_recent(self, *, limit: int, offset: int = 0) -> Sequence[Notification]: ...

    async def count_by_state(self) -> dict[str, int]: ...
