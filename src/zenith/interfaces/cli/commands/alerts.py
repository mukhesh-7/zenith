"""`zenith admin notify` — notification channels, history, and a test message.

The non-debug way to prove a channel works. `POST /api/notifications/test` is gated on
debug for the same reason `/api/discover` is: an unauthenticated endpoint that causes
outbound traffic is a facility for someone else to use. A shell command already implies
the authority.
"""

from __future__ import annotations

from zenith.bootstrap.container import Container
from zenith.interfaces.cli.output import Writer

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


async def notify(container: Container, argv: list[str], writer: Writer) -> int:
    wants_test = "--test" in argv
    unknown = [arg for arg in argv if arg not in ("--test",)]
    if unknown:
        writer.line(f"unknown argument: {' '.join(unknown)}", "red")
        writer.line("usage: notify [--test]", "dim")
        return EXIT_USAGE

    delivery = container.delivery
    if delivery is None:
        writer.line("delivery is not wired in this build.", "red")
        return EXIT_FAILED

    settings = container.settings.delivery

    writer.heading("Channels")
    if not delivery.enabled:
        writer.line("  No channel is configured, so nothing will be sent.", "yellow")
        writer.line("  Set one of these in .env and restart:", "dim")
        writer.line("    ZENITH_NOTIFY_TELEGRAM_BOT_TOKEN + ZENITH_NOTIFY_TELEGRAM_CHAT_ID", "dim")
        writer.line("    ZENITH_NOTIFY_DISCORD_WEBHOOK_URL", "dim")
    else:
        for channel in delivery.channels:
            writer.line(f"  [{writer.paint('ok  ', 'green')}] {channel}")

    writer.line()
    writer.field("Minimum significance", settings.min_significance)
    writer.field("Include derivatives", "yes" if settings.include_derivatives else "no")
    writer.field("Muted", "yes" if settings.quiet else "no")
    writer.field("Ceiling per cycle", str(settings.max_per_cycle))

    counts = await delivery.counts()
    if counts:
        writer.line()
        writer.heading("Delivery log")
        for state, count in sorted(counts.items()):
            writer.field(state, str(count))

    if not wants_test:
        return EXIT_OK

    if not delivery.enabled:
        writer.line()
        writer.line("Nothing to test: no channel is configured.", "red")
        return EXIT_FAILED

    writer.line()
    writer.heading("Sending a test message")
    outcome = await delivery.send_test()
    writer.line(f"  {outcome.summary()}")
    for error in outcome.errors:
        writer.line(f"  {writer.paint('FAIL', 'red')} {error[:160]}")
    return EXIT_OK if outcome.ok else EXIT_FAILED
