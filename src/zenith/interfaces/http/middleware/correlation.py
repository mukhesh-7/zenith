"""Correlation id middleware."""

from __future__ import annotations

import re

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from zenith.shared.observability import logging as obs_logging
from zenith.shared.observability.context import correlation_scope

HEADER = "X-Correlation-ID"

_MAX_LENGTH = 64
_SAFE = re.compile(r"[^A-Za-z0-9._:-]")


def sanitize(raw: str | None) -> str | None:
    """Inbound ids are untrusted input; an unvalidated one is a log injection vector."""
    if not raw:
        return None
    cleaned = _SAFE.sub("", raw.strip())[:_MAX_LENGTH]
    return cleaned or None


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Adopts a caller-supplied id so a trace spans process boundaries, and echoes it."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        inbound = sanitize(request.headers.get(HEADER))
        with correlation_scope(inbound) as correlation_id:
            obs_logging.bind(correlation_id=correlation_id)
            try:
                response = await call_next(request)
            finally:
                obs_logging.unbind("correlation_id")
            response.headers[HEADER] = correlation_id
            return response
