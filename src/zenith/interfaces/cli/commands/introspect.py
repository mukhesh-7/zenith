"""`info`, `probes`, `routes` — what this process is and what it was wired with.

The recurring operational question in a one-image-many-roles system is "which role am
I actually looking at, and does it have the dependency I think it has". A container
that never touches Redis reports no Redis probe, and that absence is a fact worth being
able to see rather than infer.
"""

from __future__ import annotations

import os
import sys

from zenith import __version__
from zenith.bootstrap.container import Container
from zenith.bootstrap.roles import Role, WorkerKind
from zenith.interfaces.cli.output import Writer, duration

EXIT_OK = 0
EXIT_USAGE = 2

PYTHON_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"


async def info(container: Container, arguments: list[str], writer: Writer) -> int:
    if arguments:
        writer.line(f"info takes no arguments; got {' '.join(arguments)}", "red")
        return EXIT_USAGE
    render_process(container, writer)
    return EXIT_OK


async def probes(container: Container, arguments: list[str], writer: Writer) -> int:
    if arguments:
        writer.line(f"probes takes no arguments; got {' '.join(arguments)}", "red")
        return EXIT_USAGE

    if not container.probes:
        writer.line("  this role was wired with no probes.", "dim")
        return EXIT_OK

    writer.table(
        ("PROBE", "WIRED BY"),
        ((probe.name, container.role.value) for probe in container.probes),
    )
    return EXIT_OK


async def routes(container: Container, arguments: list[str], writer: Writer) -> int:
    """The route table, built without binding a port.

    `create_app` is a factory precisely so this is possible: reading the route table
    must not open a connection pool.
    """
    if arguments:
        writer.line(f"routes takes no arguments; got {' '.join(arguments)}", "red")
        return EXIT_USAGE

    from zenith.interfaces.http.app import create_app

    app = create_app(container, manage_lifecycle=False)

    rows: list[tuple[str, str, str]] = []
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None)
        if path is None or not methods:
            continue
        verbs = ",".join(sorted(method for method in methods if method != "HEAD"))
        published = "yes" if getattr(route, "include_in_schema", False) else "no"
        rows.append((verbs, path, published))

    writer.table(("METHOD", "PATH", "IN OPENAPI"), sorted(rows, key=lambda row: row[1]))
    writer.line()
    writer.line(
        "Only health, metrics, and the operator console exist. The product API is "
        "Phase 12 — docs/phases.",
        "dim",
    )
    return EXIT_OK


def render_process(container: Container, writer: Writer) -> None:
    settings = container.settings
    lifecycle = container.lifecycle

    writer.field("version", __version__)
    writer.field("role", container.role.value)
    writer.field("environment", settings.runtime.env.value)
    writer.field("instance", settings.runtime.service_instance)
    writer.field("python", PYTHON_VERSION)
    writer.field("pid", str(os.getpid()))
    writer.field("debug", "true" if settings.runtime.debug else "false")
    writer.field("log", f"{settings.runtime.log_level.value} / {settings.runtime.log_format.value}")

    if container.role.is_long_running:
        writer.field("uptime", duration(lifecycle.uptime_s))
        writer.field("accepting traffic", "yes" if lifecycle.accepting_traffic else "no")

    writer.field("probes", ", ".join(probe.name for probe in container.probes) or "none")
    writer.field("holds scheduler lease", "yes" if container.scheduler_lease else "no")

    if container.role in (Role.SERVE, Role.API):
        writer.field("api port", str(settings.api.port))
    if container.role is Role.SERVE:
        writer.field("worker kinds", ", ".join(kind.value for kind in WorkerKind))
