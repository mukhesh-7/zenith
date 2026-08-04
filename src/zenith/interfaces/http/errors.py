"""Error taxonomy mapped to HTTP.

A client sees `safe_message` and the correlation id, never internal detail: an error
response is an information disclosure channel.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from zenith.shared.kernel.errors import FailureClass, PermanentError, ThrottledError, ZenithError
from zenith.shared.observability.context import get_correlation_id
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

_STATUS_BY_CLASS: dict[FailureClass, int] = {
    FailureClass.TRANSIENT: 503,
    FailureClass.THROTTLED: 429,
    FailureClass.PERMANENT: 400,
    FailureClass.POISON: 422,
    FailureClass.DEGRADED: 503,
}


def status_for(error: ZenithError) -> int:
    return _STATUS_BY_CLASS.get(error.failure_class, 500)


def error_body(error: ZenithError) -> dict[str, str | None]:
    return {
        "error": error.code,
        "message": error.safe_message,
        "correlation_id": get_correlation_id(),
    }


async def handle_zenith_error(_request: Request, exc: Exception) -> JSONResponse:
    error = exc if isinstance(exc, ZenithError) else PermanentError(str(exc))
    status = status_for(error)

    _log.warning(
        "http.error",
        code=error.code,
        failure_class=error.failure_class.value,
        status=status,
        detail=error.message,
        **error.details,
    )

    headers: dict[str, str] = {}
    if isinstance(error, ThrottledError) and error.retry_after_s is not None:
        headers["Retry-After"] = str(int(error.retry_after_s))

    return JSONResponse(status_code=status, content=error_body(error), headers=headers)


async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    _log.exception("http.error.unhandled", error_type=type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_error",
            "message": "An unexpected error occurred.",
            "correlation_id": get_correlation_id(),
        },
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ZenithError, handle_zenith_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
