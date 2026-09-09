"""Delivery entities.

The invariant this module exists to protect: **a duplicated message destroys trust in
the feed faster than a missed one.** Everything here is shaped around never sending the
same thing to the same place twice, even across retries, restarts and replicas.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum


class Channel(StrEnum):
    TELEGRAM = "telegram"
    DISCORD = "discord"
    WEBHOOK = "webhook"

    @property
    def display_name(self) -> str:
        return {"telegram": "Telegram", "discord": "Discord", "webhook": "Webhook"}[self.value]


class DeliveryState(StrEnum):
    """`PENDING → SENT`, or `PENDING → FAILED → …` up to the attempt limit.

    There is no `DELETED`. A message that failed permanently stays as a record of what
    was not delivered, which is the only way anyone finds out.
    """

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SUPPRESSED = "suppressed"


@dataclass(frozen=True, slots=True)
class NotificationRule:
    """When something is worth interrupting a person for.

    Configuration, not code (Phase 8's note applies here too): the threshold for "worth
    a notification" is a judgement that changes with the feed's volume, and changing it
    must not need a deploy.
    """

    min_significance: str = "significant"
    min_corroborations: int = 0
    include_derivatives: bool = False
    quiet: bool = False

    def permits(
        self, *, significance: str, corroborations: int, is_derivative: bool
    ) -> tuple[bool, str]:
        """Returns (send, why-not). The reason is kept so a silent feed is explicable."""
        if self.quiet:
            return False, "notifications are muted"
        if is_derivative and not self.include_derivatives:
            return False, "derivative of an existing model"
        order = {"noise": 0, "marginal": 1, "significant": 2}
        if order.get(significance, 0) < order.get(self.min_significance, 2):
            return False, f"significance {significance} below threshold {self.min_significance}"
        if corroborations < self.min_corroborations:
            return False, (
                f"{corroborations} corroboration(s), rule wants {self.min_corroborations}"
            )
        return True, ""


@dataclass(frozen=True, slots=True)
class Notification:
    """One message, to one channel, about one release.

    `idempotency_key` is `(release_key, channel)` and is a unique constraint in the
    database. Two schedulers racing, a retried POST, and a redeployed process all land
    on the same key, so at most one message exists however many times delivery is
    attempted.
    """

    release_key: str
    channel: Channel
    title: str
    body: str
    url: str | None = None
    state: DeliveryState = DeliveryState.PENDING
    attempts: int = 0
    created_at: datetime | None = None
    sent_at: datetime | None = None
    last_error: str | None = None
    suppressed_reason: str | None = None

    @property
    def idempotency_key(self) -> str:
        return f"{self.channel.value}:{self.release_key}"

    def sent(self, *, at: datetime) -> Notification:
        return replace(self, state=DeliveryState.SENT, sent_at=at, attempts=self.attempts + 1)

    def failed(self, *, error: str) -> Notification:
        return replace(
            self,
            state=DeliveryState.FAILED,
            attempts=self.attempts + 1,
            last_error=error[:500],
        )

    def suppressed(self, *, reason: str) -> Notification:
        """Recorded rather than dropped, so "why did I not get told about this?" has an
        answer that is not "nobody knows"."""
        return replace(self, state=DeliveryState.SUPPRESSED, suppressed_reason=reason[:200])
