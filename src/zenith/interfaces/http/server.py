"""uvicorn servers that leave the process's signal handlers alone.

`Server.serve()` normally wraps itself in `capture_signals()`, replacing the handlers
the lifecycle installed. SIGTERM would then stop the HTTP server while the rest of the
process kept running.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

import uvicorn
from fastapi import FastAPI

from zenith.bootstrap.container import Container
from zenith.interfaces.http.app import create_health_app
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)


class SignalFreeServer(uvicorn.Server):
    @contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


class BackgroundServer:
    """Serves an app as a task the owning role starts and stops."""

    def __init__(self, app: FastAPI, host: str, port: int, *, name: str) -> None:
        self._name = name
        self._config = uvicorn.Config(
            app=app,
            host=host,
            port=port,
            log_config=None,
            access_log=False,
            lifespan="off",
        )
        self._server = SignalFreeServer(self._config)
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._server.serve(), name=self._name)
        _log.info("server.started", name=self._name, port=self._config.port)

    async def stop(self) -> None:
        if self._task is None:
            return
        self._server.should_exit = True
        try:
            await asyncio.wait_for(self._task, timeout=10)
        except TimeoutError:  # pragma: no cover
            _log.warning("server.stop_timeout", name=self._name)
            self._task.cancel()
        self._task = None
        _log.info("server.stopped", name=self._name)


def health_server(container: Container) -> BackgroundServer:
    return BackgroundServer(
        create_health_app(container),
        host="0.0.0.0",  # noqa: S104
        port=container.settings.worker.health_port,
        name="health-server",
    )
