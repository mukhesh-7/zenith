"""Dependency commands.

These answer "which of the four things is broken" faster than reading four sets of
logs. Everything here reports; nothing here mutates. An operator running a diagnostic
against a production process must not be able to change its state by doing so.
"""

from __future__ import annotations

import asyncio

from zenith.bootstrap.container import Container
from zenith.interfaces.cli.commands.configuration import render_config
from zenith.interfaces.cli.commands.introspect import render_process
from zenith.interfaces.cli.options import Options, parse
from zenith.interfaces.cli.output import CLEAR_SCREEN, Writer, duration, latency
from zenith.shared.kernel.health import DependencyHealth, HealthReport, HealthStatus, check_all

DEFAULT_WAIT_TIMEOUT_S = 60.0
DEFAULT_WAIT_INTERVAL_S = 2.0
DEFAULT_WATCH_INTERVAL_S = 2.0

MIN_INTERVAL_S = 0.2

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


async def diagnose(container: Container, arguments: list[str], writer: Writer) -> int:
    """Process, configuration, and dependencies in one pass — the first thing to run."""
    if arguments:
        writer.line(f"diagnose takes no arguments; got {' '.join(arguments)}", "red")
        return EXIT_USAGE

    writer.heading("Process")
    render_process(container, writer)
    writer.line()

    writer.heading("Configuration (credentials removed)")
    render_config(container, writer, sections=None, show_defaults=False)
    writer.line()

    writer.heading("Dependencies")
    report = await check_all(container.probes)
    render_dependencies(report, writer)

    writer.line()
    writer.line(f"Overall: {writer.status(report.status)}")
    return EXIT_OK if report.is_ready else EXIT_FAILED


async def status(container: Container, arguments: list[str], writer: Writer) -> int:
    """Dependencies only — what `watch` redraws."""
    if arguments:
        writer.line(f"status takes no arguments; got {' '.join(arguments)}", "red")
        return EXIT_USAGE

    report = await check_all(container.probes)
    render_dependencies(report, writer)
    writer.line()
    writer.line(f"Overall: {writer.status(report.status)}")
    return EXIT_OK if report.is_ready else EXIT_FAILED


async def ping(container: Container, arguments: list[str], writer: Writer) -> int:
    """Probe named dependencies, or all of them.

    Exits non-zero when a *required* dependency is down, so it composes into a shell
    script. An optional dependency being down is reported but does not fail the
    command — that is the rule readiness already uses, and two definitions of "down"
    is one too many.
    """
    wanted = {name.lower() for name in arguments}
    known = {probe.name.lower() for probe in container.probes}

    if unknown := sorted(wanted - known):
        writer.line(f"no such dependency: {', '.join(unknown)}", "red")
        writer.line(f"known: {', '.join(sorted(known)) or 'none'}", "dim")
        return EXIT_USAGE

    probes = [probe for probe in container.probes if not wanted or probe.name.lower() in wanted]
    report = await check_all(probes)
    render_dependencies(report, writer)

    failed = [
        dependency
        for dependency in report.dependencies
        if dependency.status is HealthStatus.FAILED and dependency.required
    ]
    return EXIT_FAILED if failed else EXIT_OK


async def wait(container: Container, arguments: list[str], writer: Writer) -> int:
    """Block until readiness is green, or until the timeout expires.

    Exists because "wait for the stack" is otherwise re-implemented in every script
    that needs it, usually as a fixed sleep that is too short on a cold start and
    wasted time on a warm one.
    """
    options = parse(
        arguments, {"timeout": DEFAULT_WAIT_TIMEOUT_S, "interval": DEFAULT_WAIT_INTERVAL_S}
    )
    if failure := _reject(options, "wait", writer):
        return failure

    timeout = options.number("timeout")
    interval = options.number("interval", minimum=MIN_INTERVAL_S)

    writer.line(f"Waiting up to {duration(timeout)} for dependencies to become ready…", "dim")

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    attempt = 0
    report: HealthReport | None = None

    while True:
        attempt += 1
        report = await check_all(container.probes)
        if report.is_ready:
            plural = "s" if attempt != 1 else ""
            writer.line(f"  ready after {attempt} check{plural} ({writer.status(report.status)})")
            return EXIT_OK

        down = ", ".join(
            dependency.name
            for dependency in report.dependencies
            if dependency.status is HealthStatus.FAILED
        )
        remaining = deadline - loop.time()
        if remaining <= 0:
            break

        writer.line(f"  [{attempt:>3}] waiting on: {down}  ({duration(remaining)} left)", "dim")
        writer.flush()
        await asyncio.sleep(min(interval, remaining))

    writer.line()
    writer.line(f"Timed out after {duration(timeout)}.", "red", "bold")
    render_dependencies(report, writer)
    return EXIT_FAILED


async def watch(container: Container, arguments: list[str], writer: Writer) -> int:
    """Redraw the dependency board on an interval until interrupted.

    Interrupting is the documented way to stop it, so Ctrl-C exits 0 rather than
    surfacing a traceback.
    """
    options = parse(arguments, {"interval": DEFAULT_WATCH_INTERVAL_S})
    if failure := _reject(options, "watch", writer):
        return failure

    interval = options.number("interval", minimum=MIN_INTERVAL_S)

    if not writer.is_tty:
        # Repainting a screen that is really a pipe produces a file full of escape
        # codes and never terminates. One pass is the honest answer.
        writer.line("not a terminal — printing one pass instead of watching.", "dim")
        return await status(container, [], writer)

    try:
        while True:
            report = await check_all(container.probes)
            writer.raw(CLEAR_SCREEN)
            writer.heading(
                f"Zenith · {container.role.value} · refreshing every {duration(interval)}"
            )
            writer.line()
            render_dependencies(report, writer)
            writer.line()
            writer.line(f"Overall: {writer.status(report.status)}")
            writer.line("Ctrl-C to stop.", "dim")
            writer.flush()
            await asyncio.sleep(interval)
    except (KeyboardInterrupt, asyncio.CancelledError):
        writer.line()
        return EXIT_OK


def render_dependencies(report: HealthReport | None, writer: Writer) -> None:
    if report is None or not report.dependencies:
        writer.line("  no dependencies wired for this role.", "dim")
        return

    writer.table(
        ("", "DEPENDENCY", "LATENCY", "REQUIRED", "DETAIL"),
        (_row(dependency, writer) for dependency in report.dependencies),
    )


def _row(dependency: DependencyHealth, writer: Writer) -> tuple[str, str, str, str, str]:
    return (
        writer.status(dependency.status),
        dependency.name,
        latency(dependency.latency_ms),
        "yes" if dependency.required else "no",
        dependency.detail or "",
    )


def _reject(options: Options, command: str, writer: Writer) -> int | None:
    """Report a bad option list, or None when it is usable."""
    if options.error:
        writer.line(options.error, "red")
        return EXIT_USAGE
    if options.positional:
        writer.line(
            f"{command} takes no positional arguments; got {' '.join(options.positional)}", "red"
        )
        return EXIT_USAGE
    return None
