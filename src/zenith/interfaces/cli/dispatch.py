"""The operator command table.

One registry, two front ends. `zenith admin ping` and `ping` typed at the interactive
console run the same coroutine against the same container — so a command cannot work
one way and be missing the other, and adding a command means adding one entry here.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final

from zenith.bootstrap.container import Container
from zenith.interfaces.cli.commands import (
    alerts,
    configuration,
    diagnostics,
    discovery,
    introspect,
)
from zenith.interfaces.cli.output import Writer

CommandFn = Callable[[Container, list[str], Writer], Awaitable[int]]

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_USAGE: Final = 2


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    arguments: str
    summary: str
    run: CommandFn


COMMANDS: Final[tuple[Command, ...]] = (
    Command(
        "diagnose",
        "",
        "configuration summary and every dependency probe",
        diagnostics.diagnose,
    ),
    Command(
        "status",
        "",
        "one-screen dependency board",
        diagnostics.status,
    ),
    Command(
        "ping",
        "[name ...]",
        "probe dependencies once; non-zero if a required one is down",
        diagnostics.ping,
    ),
    Command(
        "wait",
        "[--timeout S] [--interval S]",
        "block until every required dependency is ready",
        diagnostics.wait,
    ),
    Command(
        "watch",
        "[--interval S]",
        "redraw the dependency board until interrupted",
        diagnostics.watch,
    ),
    Command(
        "config",
        "[section] [--all]",
        "effective configuration, credentials removed",
        configuration.config,
    ),
    Command(
        "info",
        "",
        "version, role, environment, uptime, wiring",
        introspect.info,
    ),
    Command(
        "probes",
        "",
        "the health probes this role was wired with",
        introspect.probes,
    ),
    Command(
        "routes",
        "",
        "the HTTP route table this build serves",
        introspect.routes,
    ),
    Command(
        "discover",
        "[source] [--limit N]",
        "poll sources now and catalogue what is found (fetches the live network)",
        discovery.discover,
    ),
    Command(
        "sources",
        "",
        "connector inventory, cadence, and last-success state",
        discovery.sources,
    ),
    Command(
        "notify",
        "[--test]",
        "notification channels and delivery log; --test sends a real message",
        alerts.notify,
    ),
)

_BY_NAME: Final[dict[str, Command]] = {command.name: command for command in COMMANDS}

# Recognised by both front ends but not dispatched here: the console handles them
# itself, and `admin` reports them as usage.
CONSOLE_ONLY: Final[frozenset[str]] = frozenset({"quit", "exit"})


def find(name: str) -> Command | None:
    return _BY_NAME.get(name)


def usage(*, program: str = "zenith admin") -> str:
    width = max(len(f"{c.name} {c.arguments}".strip()) for c in COMMANDS)
    lines = [f"usage: {program} <command> [args]", "", "commands:"]
    lines.extend(
        f"  {f'{command.name} {command.arguments}'.strip():<{width + 2}}{command.summary}"
        for command in COMMANDS
    )
    lines.extend(
        [
            f"  {'console':<{width + 2}}interactive operator shell",
            f"  {'help':<{width + 2}}this message",
            "",
        ]
    )
    return "\n".join(lines)


async def execute(container: Container, argv: list[str], writer: Writer) -> int:
    """Run one command. Unknown names are a usage error, not a crash."""
    if not argv:
        argv = ["diagnose"]

    name, rest = argv[0], argv[1:]

    if name in ("help", "-h", "--help"):
        writer.raw(usage())
        return EXIT_OK

    command = find(name)
    if command is None:
        writer.line(f"unknown command: {name}", "red")
        writer.line("try `help` for the list.", "dim")
        return EXIT_USAGE

    return await command.run(container, rest, writer)
