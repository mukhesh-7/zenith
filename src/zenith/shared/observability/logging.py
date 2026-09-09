"""Structured logging to stdout."""

from __future__ import annotations

import logging
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog
from structlog.types import EventDict, Processor

from zenith.shared.kernel.redaction import REDACTED, is_sensitive
from zenith.shared.observability.context import UNSET, get_correlation_id


def _add_correlation_id(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
    event_dict["correlation_id"] = get_correlation_id() or UNSET
    return event_dict


def _redact_sensitive(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
    """A log line is blanked outright, never scrubbed.

    Logs are shipped, indexed, and retained; a scheme-and-host DSN in a search index is
    still more than a log line needs. The operator config view scrubs instead — see
    `shared.kernel.redaction`.
    """
    for key in list(event_dict.keys()):
        if is_sensitive(key):
            event_dict[key] = REDACTED
    return event_dict


def _service_context(service_name: str, instance: str, environment: str) -> Processor:
    def processor(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
        event_dict.setdefault("service", service_name)
        event_dict.setdefault("instance", instance)
        event_dict.setdefault("env", environment)
        return event_dict

    return processor


def configure_logging(
    *,
    level: str = "info",
    json_output: bool = True,
    service_name: str = "zenith",
    instance: str = "local",
    environment: str = "local",
) -> None:
    numeric_level = logging.getLevelNamesMapping().get(level.upper(), logging.INFO)

    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        _service_context(service_name, instance, environment),
        _add_correlation_id,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
        _redact_sensitive,
    ]

    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())
    )

    # structlog and the stdlib loggers (uvicorn, sqlalchemy, botocore) share one handler
    # so the stream has a single format.
    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared_processors,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                renderer,
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(numeric_level)

    for noisy in ("uvicorn", "uvicorn.access", "uvicorn.error", "botocore", "aiobotocore"):
        logging.getLogger(noisy).handlers = []
        logging.getLogger(noisy).propagate = True


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger


def bind(**values: Any) -> None:
    structlog.contextvars.bind_contextvars(**values)


def unbind(*keys: str) -> None:
    structlog.contextvars.unbind_contextvars(*keys)


def redact_mapping(values: MutableMapping[str, Any]) -> dict[str, Any]:
    return dict(_redact_sensitive(None, "", dict(values)))
