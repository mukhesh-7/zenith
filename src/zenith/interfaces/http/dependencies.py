"""FastAPI dependency providers.

`Depends` hands routes objects that already exist; it does not build the object graph.
Workers and the CLI have no FastAPI, so assembly cannot live in a web framework.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from zenith.bootstrap.container import Container
from zenith.bootstrap.lifecycle import Lifecycle
from zenith.shared.config.settings import Settings
from zenith.shared.kernel.health import HealthProbe

CONTAINER_STATE_KEY = "zenith_container"


def get_container(request: Request) -> Container:
    container: Container = getattr(request.app.state, CONTAINER_STATE_KEY)
    return container


def get_settings(container: Annotated[Container, Depends(get_container)]) -> Settings:
    return container.settings


def get_lifecycle(container: Annotated[Container, Depends(get_container)]) -> Lifecycle:
    return container.lifecycle


def get_probes(container: Annotated[Container, Depends(get_container)]) -> tuple[HealthProbe, ...]:
    return container.probes


ContainerDep = Annotated[Container, Depends(get_container)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
LifecycleDep = Annotated[Lifecycle, Depends(get_lifecycle)]
ProbesDep = Annotated[tuple[HealthProbe, ...], Depends(get_probes)]
