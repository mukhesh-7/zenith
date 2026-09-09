"""`zenith admin discover` and `zenith admin sources`.

The non-debug way to trigger a poll. `POST /api/discover` is gated on debug because an
unauthenticated endpoint that causes outbound traffic is a facility for someone else to
spend your egress budget; a shell command already implies the authority to do it.
"""

from __future__ import annotations

from zenith.bootstrap.container import Container
from zenith.interfaces.cli.options import parse
from zenith.interfaces.cli.output import Writer, duration
from zenith.interfaces.pipeline import DiscoveryPipeline

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

DEFAULT_LIMIT = 50.0
MAX_LIMIT = 100


async def discover(container: Container, argv: list[str], writer: Writer) -> int:
    """Poll one source or all of them, then catalogue what survived the filter."""
    options = parse(argv, {"limit": DEFAULT_LIMIT})
    if options.error is not None:
        writer.line(options.error, "red")
        return EXIT_USAGE
    if len(options.positional) > 1:
        writer.line(f"expected at most one source, got: {' '.join(options.positional)}", "red")
        return EXIT_USAGE

    source_id = options.positional[0] if options.positional else None
    limit = min(int(options.number("limit", minimum=1)), MAX_LIMIT)

    discovery = container.discovery
    catalog = container.catalog
    if discovery is None or catalog is None:
        writer.line("discovery is not wired in this build.", "red")
        writer.line("set ZENITH_DISCOVERY_ENABLED=true and restart.", "dim")
        return EXIT_FAILED

    known = {source.source_id for source in discovery.sources()}
    if source_id is not None and source_id not in known:
        writer.line(f"unknown source: {source_id}", "red")
        writer.line(f"known: {', '.join(sorted(known)) or 'none'}", "dim")
        return EXIT_USAGE

    writer.heading("Discovering")
    writer.line(
        f"  {source_id or 'every enabled source'} · up to {limit} items · live network fetch",
        "dim",
    )
    writer.flush()

    pipeline = DiscoveryPipeline(
        discovery=discovery,
        catalog=catalog,
        clock=container.clock,
        delivery=container.delivery,
        max_notifications=container.settings.delivery.max_per_cycle,
    )
    result = await pipeline.run(source_id=source_id, limit=limit)

    writer.line()
    for outcome in result.outcomes:
        if outcome.ok:
            writer.line(f"  [{writer.paint('ok  ', 'green')}] {outcome.summary}")
        else:
            writer.line(f"  [{writer.paint('FAIL', 'red')}] {outcome.summary}")
            if outcome.error_detail:
                writer.line(f"         {outcome.error_detail[:160]}", "dim")

    writer.line()
    writer.field("Items seen", str(result.items_seen))
    writer.field("New announcements", str(result.announcements_new))
    writer.field("Filtered as noise", str(result.filtered_out))
    writer.field("Releases opened", str(result.releases_opened))
    writer.field("Models catalogued", str(result.models_registered))
    if container.delivery is not None and container.delivery.enabled:
        writer.field("Notifications sent", str(result.notifications_sent))

    if result.failures:
        writer.line()
        writer.line(f"{len(result.failures)} failure(s):", "yellow")
        for failure in result.failures[:10]:
            writer.line(f"  · {failure}", "dim")

    return EXIT_OK if result.ok else EXIT_FAILED


async def sources(container: Container, argv: list[str], writer: Writer) -> int:
    """Connector inventory and operational state."""
    _ = argv
    discovery = container.discovery
    if discovery is None:
        writer.line("discovery is not wired in this build.", "red")
        return EXIT_FAILED

    runs = {run.source_id: run for run in await discovery.connector_status()}

    writer.heading("Sources")
    rows = []
    for source in discovery.sources():
        run = runs.get(source.source_id)
        rows.append(
            [
                source.source_id,
                f"rung {int(source.rung)}",
                source.trust_tier.value,
                source.egress_domain,
                duration(float(source.poll_interval_s)),
                _ago(run),
                str(run.items_last_run) if run else "-",
                str(run.consecutive_failures) if run else "-",
            ]
        )
    writer.table(
        ["SOURCE", "RUNG", "TRUST", "DOMAIN", "EVERY", "LAST SUCCESS", "YIELD", "FAILS"], rows
    )

    if not any(runs.values()):
        writer.line()
        writer.line("No source has run yet. Try `discover`.", "dim")
    return EXIT_OK


def _ago(run: object) -> str:
    last = getattr(run, "last_success_at", None)
    return last.isoformat(timespec="seconds") if last is not None else "never"
