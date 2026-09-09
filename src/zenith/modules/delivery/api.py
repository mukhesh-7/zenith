"""The delivery module's public surface."""

from __future__ import annotations

from collections.abc import Sequence

from zenith.modules.delivery.application.notify import DeliveryOutcome, NotifyReleases
from zenith.modules.delivery.application.ports import NotificationRepository
from zenith.modules.delivery.domain.entities import (
    Channel,
    DeliveryState,
    Notification,
    NotificationRule,
)
from zenith.modules.delivery.domain.formatting import ReleaseSummary

__all__ = [
    "Channel",
    "DeliveryOutcome",
    "DeliveryService",
    "DeliveryState",
    "Notification",
    "NotificationRule",
    "ReleaseSummary",
]


class DeliveryService:
    """ "Tell someone." — the module, as one object."""

    def __init__(self, *, notify: NotifyReleases, notifications: NotificationRepository) -> None:
        self._notify = notify
        self._notifications = notifications

    @property
    def channels(self) -> tuple[str, ...]:
        return tuple(channel.value for channel in self._notify.active_channels)

    @property
    def enabled(self) -> bool:
        return bool(self._notify.active_channels)

    async def announce(self, summaries: Sequence[ReleaseSummary]) -> DeliveryOutcome:
        return await self._notify(summaries)

    async def send_test(self) -> DeliveryOutcome:
        return await self._notify.send_test()

    async def recent(self, *, limit: int = 50, offset: int = 0) -> Sequence[Notification]:
        return await self._notifications.list_recent(limit=limit, offset=offset)

    async def counts(self) -> dict[str, int]:
        return await self._notifications.count_by_state()
