"""The web application route.

Out of the OpenAPI document: it is an application, not an API. `/openapi.json`
describes the contract a client codes against, and a mixed document trains people to
ignore it.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from zenith.interfaces.http.webapp import render_app

router = APIRouter(tags=["app"], include_in_schema=False)


@router.get("/", summary="The Zenith web application")
async def index(request: Request) -> HTMLResponse:
    base = str(request.scope.get("root_path", "") or "")
    return HTMLResponse(render_app(base))


@router.get("/browse", summary="Alias kept for older links")
async def browse_alias(request: Request) -> RedirectResponse:
    base = str(request.scope.get("root_path", "") or "")
    return RedirectResponse(url=f"{base}/", status_code=307)
