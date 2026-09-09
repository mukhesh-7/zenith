"""Role dispatch.

    zenith serve                 API, scheduler, and workers in one process
    zenith api
    zenith worker ingest
    zenith scheduler
    zenith migrate upgrade head
    zenith admin diagnose

Configuration is validated before anything is constructed, so a misconfigured process
exits here naming the variable rather than failing later inside a connection pool.
"""

from __future__ import annotations

import sys

from zenith import __version__
from zenith.bootstrap.roles import Role, WorkerKind
from zenith.shared.config.settings import Settings, load_settings
from zenith.shared.kernel.errors import ConfigurationError
from zenith.shared.observability.logging import configure_logging, get_logger
from zenith.shared.observability.tracing import configure_tracing, shutdown_tracing

EXIT_OK = 0
EXIT_USAGE = 2

# EX_CONFIG from sysexits.h. An orchestrator will restart a container forever, so a
# distinct code makes misconfiguration legible instead of looking like a crash loop.
EXIT_CONFIG = 78

USAGE = """\
usage: zenith <role> [args]

roles:
  serve                      API, scheduler, and workers in one process
  api                        serve the HTTP API only
  worker <kind>              ingest, render, analysis, browser, delivery
  scheduler                  fire scheduled triggers (leader-elected)
  migrate [upgrade head]     apply migrations, then provision buckets
  admin <command>            operator CLI; try: admin help
  version                    print the version and exit

admin commands:
  diagnose                   configuration and every dependency probe
  status | watch             the dependency board, once or continuously
  ping [name ...]            probe dependencies; non-zero if a required one is down
  wait [--timeout S]         block until dependencies are ready
  config [section] [--all]   effective configuration, credentials removed
  info | probes | routes     what this process is and what it was wired with
  console                    interactive operator shell
"""


def _configure_observability(settings: Settings, role_name: str) -> None:
    configure_logging(
        level=settings.runtime.log_level.value,
        json_output=settings.json_logs,
        service_name=f"zenith-{role_name}",
        instance=settings.runtime.service_instance,
        environment=settings.runtime.env.value,
    )
    configure_tracing(
        enabled=settings.observability.otel_enabled,
        endpoint=settings.observability.otel_exporter_otlp_endpoint or None,
        service_name=f"zenith-{role_name}",
        service_version=__version__,
        instance=settings.runtime.service_instance,
        environment=settings.runtime.env.value,
        sample_ratio=settings.observability.otel_trace_sample_ratio,
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if not args or args[0] in ("-h", "--help", "help"):
        sys.stderr.write(USAGE)
        return EXIT_USAGE

    if args[0] in ("version", "--version"):
        sys.stdout.write(f"zenith {__version__}\n")
        return EXIT_OK

    try:
        role = Role(args[0])
    except ValueError:
        sys.stderr.write(f"unknown role: {args[0]}\n\n{USAGE}")
        return EXIT_USAGE

    rest = args[1:]

    try:
        settings = load_settings()
    except ConfigurationError as exc:
        sys.stderr.write(f"{exc.message}\n")
        return EXIT_CONFIG

    role_name = f"{role.value}-{rest[0]}" if role is Role.WORKER and rest else role.value
    _configure_observability(settings, role_name)
    log = get_logger(__name__)
    log.info("process.starting", role=role.value, args=rest, version=__version__)

    try:
        return _dispatch(role, rest, settings)
    except KeyboardInterrupt:  # pragma: no cover
        return EXIT_OK
    finally:
        shutdown_tracing()


def _dispatch(role: Role, rest: list[str], settings: Settings) -> int:  # noqa: PLR0911
    """Roles are imported lazily: the API has no reason to load Alembic, and the
    migrator none to load uvicorn."""
    match role:
        case Role.SERVE:
            from zenith.bootstrap.roles import serve

            return serve.run(settings)

        case Role.API:
            from zenith.bootstrap.roles import api

            return api.run(settings)

        case Role.WORKER:
            from zenith.bootstrap.roles import worker

            if not rest:
                sys.stderr.write(f"worker requires a kind\n\n{USAGE}")
                return EXIT_USAGE
            try:
                kind = WorkerKind(rest[0])
            except ValueError:
                kinds = ", ".join(k.value for k in WorkerKind)
                sys.stderr.write(f"unknown worker kind: {rest[0]}\nexpected one of: {kinds}\n")
                return EXIT_USAGE
            return worker.run(settings, kind)

        case Role.SCHEDULER:
            from zenith.bootstrap.roles import scheduler

            return scheduler.run(settings)

        case Role.MIGRATE:
            from zenith.bootstrap.roles import migrate

            return migrate.run(settings, rest or None)

        case Role.ADMIN:
            from zenith.bootstrap.roles import admin

            return admin.run(settings, rest or None)


if __name__ == "__main__":
    sys.exit(main())
