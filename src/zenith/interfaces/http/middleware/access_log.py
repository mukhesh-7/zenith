"""Access logging and RED metrics."""

from __future__ import annotations

import time
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Match, Route

from zenith.shared.observability.logging import get_logger
from zenith.shared.observability.metrics import HTTP_REQUEST_DURATION, HTTP_REQUESTS

_log = get_logger("zenith.http.access")

_QUIET_PREFIXES = ("/health", "/metrics")
_SERVER_ERROR = 500
_CLIENT_ERROR = 400


def route_template(request: Request) -> str:
    """The matched path template. Labelling metrics by raw path would make cardinality
    proportional to traffic, and an unmatched path is attacker-controlled."""
    for route in request.app.routes:
        if isinstance(route, Route):
            match, _ = route.matches(request.scope)
            if match is Match.FULL:
                return route.path
    return "unmatched"


class AccessLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        started = time.perf_counter()
        method = request.method

        try:
            response = await call_next(request)
        except Exception:
            elapsed = time.perf_counter() - started
            template = route_template(request)
            self._observe(method, template, "500", elapsed)
            _log.exception(
                "http.request.failed",
                method=method,
                route=template,
                duration_ms=round(elapsed * 1000, 2),
            )
            raise

        elapsed = time.perf_counter() - started
        template = route_template(request)
        self._observe(method, template, str(response.status_code), elapsed)

        fields: dict[str, Any] = {
            "method": method,
            "route": template,
            "status": response.status_code,
            "duration_ms": round(elapsed * 1000, 2),
        }
        if template.startswith(_QUIET_PREFIXES):
            _log.debug("http.request", **fields)
        elif response.status_code >= _SERVER_ERROR:
            _log.error("http.request", **fields)
        elif response.status_code >= _CLIENT_ERROR:
            _log.warning("http.request", **fields)
        else:
            _log.info("http.request", **fields)

        return response

    @staticmethod
    def _observe(method: str, template: str, status: str, elapsed: float) -> None:
        HTTP_REQUESTS.labels(method=method, route=template, status=status).inc()
        HTTP_REQUEST_DURATION.labels(method=method, route=template).observe(elapsed)
