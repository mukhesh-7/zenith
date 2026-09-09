"""Sending notifications about new releases.

The order of operations is the whole design:

    claim the key  →  send  →  mark sent

Claiming first means a crash between claiming and sending loses a message. Sending
first means a crash between sending and recording *duplicates* one. Given the choice,
this module loses messages, because the vault is explicit that a duplicate destroys
trust in the feed faster than a miss does — and a missed release is still visible in the
UI, whereas a duplicate is not recoverable.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from zenith.modules.delivery.application.ports import MessageSender, NotificationRepository
from zenith.modules.delivery.domain.entities import (
    Channel,
    DeliveryState,
    Notification,
    NotificationRule,
)
from zenith.modules.delivery.domain.formatting import ReleaseSummary, plain_body, title_for
from zenith.shared.kernel.clock import Clock
from zenith.shared.kernel.errors import ZenithError
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DeliveryOutcome:
    sent: int = 0
    suppressed: int = 0
    already_sent: int = 0
    failed: int = 0
    channels: tuple[str, ...] = field(default_factory=tuple)
    errors: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        if not self.channels:
            return "no channel configured"
        return (
            f"{self.sent} sent · {self.already_sent} already sent · "
            f"{self.suppressed} suppressed · {self.failed} failed"
        )


class NotifyReleases:
    def __init__(
        self,
        *,
        senders: Sequence[MessageSender],
        notifications: NotificationRepository,
        rule: NotificationRule,
        clock: Clock,
    ) -> None:
        self._senders = [sender for sender in senders if sender.configured]
        self._notifications = notifications
        self._rule = rule
        self._clock = clock

    @property
    def active_channels(self) -> tuple[Channel, ...]:
        return tuple(sender.channel for sender in self._senders)

    async def __call__(self, summaries: Sequence[ReleaseSummary]) -> DeliveryOutcome:
        if not self._senders:
            return DeliveryOutcome()

        sent = suppressed = already = failed = 0
        errors: list[str] = []

        for summary in summaries:
            allowed, why_not = self._rule.permits(
                significance=summary.significance,
                corroborations=summary.corroborations,
                is_derivative=summary.is_derivative,
            )
            for sender in self._senders:
                notification = Notification(
                    release_key=summary.name,
                    channel=sender.channel,
                    title=title_for(summary),
                    body=plain_body(summary),
                    url=summary.url,
                    created_at=self._clock.now(),
                )

                if await self._notifications.exists(notification.idempotency_key):
                    already += 1
                    continue

                if not allowed:
                    # Recorded, not skipped: "why was I not told about this?" needs an
                    # answer, and the suppression reason is that answer.
                    await self._notifications.add(notification.suppressed(reason=why_not))
                    suppressed += 1
                    continue

                claimed = await self._notifications.add(notification)
                if not claimed:
                    # Another replica claimed the key between the check and the insert.
                    already += 1
                    continue

                try:
                    await sender.send(
                        title=notification.title, body=notification.body, url=notification.url
                    )
                except ZenithError as exc:
                    await self._notifications.update(notification.failed(error=exc.message))
                    errors.append(f"{sender.channel.value}: {exc.message[:120]}")
                    failed += 1
                except Exception as exc:  # noqa: BLE001
                    detail = f"{type(exc).__name__}: {exc}"
                    await self._notifications.update(notification.failed(error=detail))
                    errors.append(f"{sender.channel.value}: {detail[:120]}")
                    failed += 1
                else:
                    await self._notifications.update(notification.sent(at=self._clock.now()))
                    sent += 1

        outcome = DeliveryOutcome(
            sent=sent,
            suppressed=suppressed,
            already_sent=already,
            failed=failed,
            channels=tuple(channel.value for channel in self.active_channels),
            errors=tuple(errors),
        )
        _log.info("delivery.complete", summary=outcome.summary(), channels=list(outcome.channels))
        return outcome

    async def send_test(self) -> DeliveryOutcome:
        """Prove a channel works without waiting for a release.

        Deliberately bypasses the delivery log: a test message is not about a release,
        has no idempotency key worth keeping, and must be repeatable.
        """
        sent = failed = 0
        errors: list[str] = []
        for sender in self._senders:
            try:
                await sender.send(
                    title="Zenith test notification",
                    body="If you can read this, the channel is configured correctly.",
                    url=None,
                )
            except Exception as exc:  # noqa: BLE001
                failed += 1
                errors.append(f"{sender.channel.value}: {type(exc).__name__}: {exc}")
            else:
                sent += 1
        return DeliveryOutcome(
            sent=sent,
            failed=failed,
            channels=tuple(channel.value for channel in self.active_channels),
            errors=tuple(errors),
        )


def pending_states() -> tuple[DeliveryState, ...]:
    return (DeliveryState.PENDING, DeliveryState.FAILED)
