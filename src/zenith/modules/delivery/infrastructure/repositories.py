"""Delivery persistence."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from zenith.modules.delivery.domain.entities import Channel, DeliveryState, Notification
from zenith.modules.delivery.infrastructure.tables import NotificationRow
from zenith.platform.db.engine import session_scope


def notification_from_row(row: NotificationRow) -> Notification:
    return Notification(
        release_key=row.release_key,
        channel=Channel(row.channel),
        title=row.title,
        body=row.body,
        url=row.url,
        state=DeliveryState(row.state),
        attempts=row.attempts,
        created_at=row.created_at,
        sent_at=row.sent_at,
        last_error=row.last_error,
        suppressed_reason=row.suppressed_reason,
    )


class SqlNotificationRepository:
    """Each method owns its transaction.

    Deliberate: the claim must commit *before* the message is sent, or a crash between
    the two would leave the key unclaimed and the next cycle would send it again.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def exists(self, idempotency_key: str) -> bool:
        async with session_scope(self._session_factory) as session:
            row = await session.get(NotificationRow, idempotency_key)
            return row is not None

    async def add(self, notification: Notification) -> bool:
        """Claim the key. False means somebody else already has it."""
        async with session_scope(self._session_factory) as session:
            statement = (
                insert(NotificationRow)
                .values(
                    idempotency_key=notification.idempotency_key,
                    release_key=notification.release_key,
                    channel=notification.channel.value,
                    title=notification.title,
                    body=notification.body,
                    url=notification.url,
                    state=notification.state.value,
                    attempts=notification.attempts,
                    created_at=notification.created_at,
                    sent_at=notification.sent_at,
                    last_error=notification.last_error,
                    suppressed_reason=notification.suppressed_reason,
                )
                # The race is resolved here, by the database, not by the check above.
                .on_conflict_do_nothing(index_elements=[NotificationRow.idempotency_key])
                .returning(NotificationRow.idempotency_key)
            )
            result = await session.execute(statement)
            return result.scalar_one_or_none() is not None

    async def update(self, notification: Notification) -> None:
        async with session_scope(self._session_factory) as session:
            row = await session.get(NotificationRow, notification.idempotency_key)
            if row is None:
                return
            row.state = notification.state.value
            row.attempts = notification.attempts
            row.sent_at = notification.sent_at
            row.last_error = notification.last_error
            row.suppressed_reason = notification.suppressed_reason

    async def list_recent(self, *, limit: int, offset: int = 0) -> Sequence[Notification]:
        async with session_scope(self._session_factory) as session:
            result = await session.execute(
                select(NotificationRow)
                .order_by(NotificationRow.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return [notification_from_row(row) for row in result.scalars()]

    async def count_by_state(self) -> dict[str, int]:
        async with session_scope(self._session_factory) as session:
            result = await session.execute(
                select(NotificationRow.state, func.count()).group_by(NotificationRow.state)
            )
            return {str(state): int(count) for state, count in result.all()}
