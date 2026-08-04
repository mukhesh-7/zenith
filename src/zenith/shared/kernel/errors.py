"""Error taxonomy.

Failures are classified before they are handled: retrying a permanent failure burns
the rate-limit budget transient ones need, and retrying a poison message forever stops
the queue.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class FailureClass(StrEnum):
    TRANSIENT = "transient"
    THROTTLED = "throttled"
    PERMANENT = "permanent"
    POISON = "poison"
    DEGRADED = "degraded"

    @property
    def is_retryable(self) -> bool:
        return self in (FailureClass.TRANSIENT, FailureClass.THROTTLED, FailureClass.DEGRADED)

    @property
    def should_dead_letter(self) -> bool:
        return self in (FailureClass.PERMANENT, FailureClass.POISON)


class ZenithError(Exception):
    """`message` and `details` are for logs; only `safe_message` reaches a client."""

    failure_class: FailureClass = FailureClass.PERMANENT
    code: str = "zenith_error"

    def __init__(
        self,
        message: str,
        *,
        safe_message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.safe_message = safe_message or "The request could not be completed."
        self.details: dict[str, Any] = details or {}

    def __repr__(self) -> str:
        return f"{type(self).__name__}(code={self.code!r}, class={self.failure_class.value!r})"


class ConfigurationError(ZenithError):
    failure_class = FailureClass.PERMANENT
    code = "configuration_error"


class TransientError(ZenithError):
    failure_class = FailureClass.TRANSIENT
    code = "transient_error"


class ThrottledError(ZenithError):
    failure_class = FailureClass.THROTTLED
    code = "throttled"

    def __init__(
        self,
        message: str,
        *,
        retry_after_s: float | None = None,
        safe_message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, safe_message=safe_message, details=details)
        self.retry_after_s = retry_after_s


class PermanentError(ZenithError):
    failure_class = FailureClass.PERMANENT
    code = "permanent_error"


class PoisonError(ZenithError):
    failure_class = FailureClass.POISON
    code = "poison_error"


class DegradedError(ZenithError):
    failure_class = FailureClass.DEGRADED
    code = "degraded"


class DependencyUnavailableError(DegradedError):
    code = "dependency_unavailable"

    def __init__(
        self,
        dependency: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            safe_message="A backing service is temporarily unavailable.",
            details={**(details or {}), "dependency": dependency},
        )
        self.dependency = dependency
