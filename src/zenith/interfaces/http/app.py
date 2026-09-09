"""FastAPI application factory.

A factory rather than a module-level `app`: importing this file to read a route table
must not open a connection pool, and tests need to vary the object graph.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from zenith import __version__
from zenith.bootstrap.container import Container
from zenith.interfaces.http.dependencies import CONTAINER_STATE_KEY
from zenith.interfaces.http.errors import install_error_handlers
from zenith.interfaces.http.middleware.access_log import AccessLogMiddleware
from zenith.interfaces.http.middleware.correlation import CorrelationIdMiddleware
from zenith.interfaces.http.routers import browse, catalog, health, insights, metrics, ops
from zenith.shared.kernel.health import check_all
from zenith.shared.observability.logging import get_logger
from zenith.shared.observability.metrics import PROCESS_INFO

_log = get_logger(__name__)


def _build_lifespan(
    container: Container,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        settings = container.settings
        lifecycle = container.lifecycle

        PROCESS_INFO.labels(
            version=__version__,
            role=container.role.value,
            env=settings.runtime.env.value,
        ).set(1)

        _log.info("boot.configuration", **settings.describe())

        # Probed once and logged, but startup is not gated on it: refusing to start
        # because a dependency blipped turns a short outage into a crash-loop, and
        # readiness already reflects the state.
        report = await check_all(container.probes)
        _log.info(
            "boot.dependencies",
            status=report.status.value,
            dependencies={dep.name: dep.status.value for dep in report.dependencies},
        )

        lifecycle.mark_started()
        try:
            yield
        finally:
            await lifecycle.shutdown()

    return lifespan


def _install_common(app: FastAPI, container: Container) -> None:
    setattr(app.state, CONTAINER_STATE_KEY, container)

    # Middleware runs in reverse registration order: correlation is added last so it
    # runs outermost and the access log has an id to attach to.
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(CorrelationIdMiddleware)

    install_error_handlers(app)
    app.include_router(health.router)
    if container.settings.observability.metrics_enabled:
        app.include_router(metrics.router)
    # Included on the worker and scheduler health apps too: a background role is
    # exactly the one you cannot curl your way around, and it already serves the
    # probes the console reads.
    if container.settings.api.ops_console:
        app.include_router(ops.router)


def create_app(container: Container, *, manage_lifecycle: bool = True) -> FastAPI:
    """`manage_lifecycle=False` when the caller owns startup and shutdown, as the
    combined runner does."""
    settings = container.settings
    app = FastAPI(
        title="Zenith",
        description="AI model intelligence platform.",
        version=__version__,
        root_path=settings.api.root_path,
        docs_url="/docs" if settings.runtime.debug else None,
        redoc_url=None,
        openapi_url="/openapi.json",
        lifespan=_build_lifespan(container) if manage_lifecycle else None,
    )

    origins = settings.api.allowed_origins
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(origins),
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
        )

    _install_common(app, container)

    # The catalog surface exists only where the pipeline was wired. A worker's health
    # app has no discovery service, and a route that would 500 on every call is worse
    # than a route that is honestly absent.
    if container.discovery is not None and container.catalog is not None:
        app.include_router(catalog.router)
        app.include_router(browse.router)

        # Comparison and notifications depend on different modules again. Registered
        # separately so a build without them serves an honest 404 rather than a route
        # that raises on every call.
        if container.competition is not None and container.delivery is not None:
            app.include_router(insights.router)

    return app


def create_health_app(container: Container) -> FastAPI:
    """Health and metrics only, for roles with no HTTP surface of their own."""
    app = FastAPI(
        title=f"Zenith {container.role.value} (health)",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    _install_common(app, container)
    return app
