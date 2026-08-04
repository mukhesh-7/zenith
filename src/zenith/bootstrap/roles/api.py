"""The `api` role."""

from __future__ import annotations

import uvicorn

from zenith.bootstrap.container import build_container
from zenith.bootstrap.roles import Role
from zenith.interfaces.http.app import create_app
from zenith.shared.config.settings import Settings


def run(settings: Settings) -> int:
    """uvicorn owns signal handling here; lifespan shutdown releases the container."""
    container = build_container(settings, Role.API)
    app = create_app(container)

    uvicorn.run(
        app,
        host=settings.api.host,
        port=settings.api.port,
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=int(settings.worker.shutdown_grace_s),
        server_header=False,
    )
    return 0
