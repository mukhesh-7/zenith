"""Operator surface: the console page and the two facts it needs.

Deliberately outside the published API contract (`include_in_schema=False`), for the
same reason `/metrics` is: this is an operational surface that may change whenever
operations needs it to, and the product API is a versioned promise owned by Phase 12.
Mixing the two would make an operator convenience into a compatibility obligation.

Everything here is read-only.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse

from zenith import __version__
from zenith.interfaces.http.console import render_console
from zenith.interfaces.http.dependencies import ContainerDep

router = APIRouter(prefix="/ops", tags=["operations"], include_in_schema=False)

PYTHON_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"


@router.get("", response_class=HTMLResponse, summary="Operator console")
@router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def console(request: Request, container: ContainerDep) -> HTMLResponse:
    """Both spellings are registered because an operator types whichever they type,
    and a 404 on a trailing slash reads as "the console is not deployed"."""
    if not container.settings.api.ops_console:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    root_path: str = request.scope.get("root_path", "")
    return HTMLResponse(render_console(root_path))


@router.get("/info", summary="Process facts")
async def info(container: ContainerDep) -> dict[str, Any]:
    """What this process is. Static facts plus the two that move: uptime and whether
    it is still accepting traffic."""
    settings = container.settings
    lifecycle = container.lifecycle
    started_at = lifecycle.started_at

    return {
        "name": "zenith",
        "version": __version__,
        "role": container.role.value,
        "env": settings.runtime.env.value,
        "instance": settings.runtime.service_instance,
        "python": PYTHON_VERSION,
        "pid": os.getpid(),
        "debug": settings.runtime.debug,
        "started_at": started_at.isoformat() if started_at else None,
        "uptime_s": lifecycle.uptime_s,
        "startup_complete": lifecycle.startup_complete,
        "accepting_traffic": lifecycle.accepting_traffic,
        "shutting_down": lifecycle.shutting_down,
        "probes": [probe.name for probe in container.probes],
    }


@router.get("/config", summary="Effective configuration, credentials removed")
async def config(container: ContainerDep) -> dict[str, Any]:
    """Served only in debug mode.

    The values are already scrubbed — a DSN keeps its host and loses its userinfo — so
    this is not withheld because it leaks credentials. It is withheld because internal
    hostnames, ports, and bucket names are a map of the inside of the network, and a
    map is worth something to an attacker who has reached the edge. An operator who
    needs it in a deployed environment has shell access and `zenith admin config`,
    which is a stronger thing to hold than a URL.

    200 with `available: false` rather than 404, so the console can say *why* the
    panel is empty instead of rendering an error.
    """
    if not container.settings.runtime.debug:
        return {
            "available": False,
            "reason": "config is served only when ZENITH_DEBUG=true; use `zenith admin config`",
            "settings": [],
        }

    return {
        "available": True,
        "reason": None,
        "settings": [
            {
                "section": view.section,
                "variable": view.variable,
                "value": view.value,
                "origin": view.origin,
                "required": view.required,
            }
            for view in container.settings.describe_full()
            if view.origin == "env"
        ],
    }
