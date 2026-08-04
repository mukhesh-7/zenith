"""Process roles.

One image, many roles, selected by the container command. A role is not an
environment: the same role runs identically everywhere and differs only in
configuration.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    SERVE = "serve"
    API = "api"
    WORKER = "worker"
    SCHEDULER = "scheduler"
    MIGRATE = "migrate"
    ADMIN = "admin"

    @property
    def is_long_running(self) -> bool:
        return self in (Role.SERVE, Role.API, Role.WORKER, Role.SCHEDULER)

    @property
    def needs_lease(self) -> bool:
        return self in (Role.SERVE, Role.SCHEDULER)


class WorkerKind(StrEnum):
    """Each kind has its own resource profile: Chromium needs ~700 MB per context,
    matplotlib needs a core per figure, an LLM call needs only time. One pool would be
    sized by the worst dimension of all three."""

    INGEST = "ingest"
    RENDER = "render"
    ANALYSIS = "analysis"
    BROWSER = "browser"
    DELIVERY = "delivery"
