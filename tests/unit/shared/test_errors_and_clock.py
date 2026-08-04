"""The error taxonomy and the clock."""

from __future__ import annotations

from datetime import UTC, datetime

from tests.fakes.clock import FrozenClock
from zenith.shared.kernel.clock import Clock, SystemClock
from zenith.shared.kernel.errors import (
    ConfigurationError,
    DegradedError,
    DependencyUnavailableError,
    FailureClass,
    PermanentError,
    PoisonError,
    ThrottledError,
    TransientError,
    ZenithError,
)


class TestFailureClass:
    def test_only_transient_throttled_and_degraded_are_retryable(self) -> None:
        """Retrying a permanent failure burns the budget transient ones need."""
        assert FailureClass.TRANSIENT.is_retryable
        assert FailureClass.THROTTLED.is_retryable
        assert FailureClass.DEGRADED.is_retryable
        assert not FailureClass.PERMANENT.is_retryable
        assert not FailureClass.POISON.is_retryable

    def test_permanent_and_poison_dead_letter(self) -> None:
        """Retrying a poison message forever is how a queue stops moving."""
        assert FailureClass.PERMANENT.should_dead_letter
        assert FailureClass.POISON.should_dead_letter
        assert not FailureClass.TRANSIENT.should_dead_letter

    def test_no_class_both_retries_and_dead_letters_immediately(self) -> None:
        for failure_class in FailureClass:
            assert not (failure_class.is_retryable and failure_class.should_dead_letter)


class TestErrorTypes:
    def test_each_error_carries_its_class(self) -> None:
        assert TransientError("x").failure_class is FailureClass.TRANSIENT
        assert ThrottledError("x").failure_class is FailureClass.THROTTLED
        assert PermanentError("x").failure_class is FailureClass.PERMANENT
        assert PoisonError("x").failure_class is FailureClass.POISON
        assert DegradedError("x").failure_class is FailureClass.DEGRADED
        assert ConfigurationError("x").failure_class is FailureClass.PERMANENT

    def test_internal_detail_is_not_the_safe_message(self) -> None:
        error = ZenithError("connection to postgres://user:hunter2@db failed")
        assert "hunter2" in error.message
        assert "hunter2" not in error.safe_message

    def test_safe_message_can_be_supplied(self) -> None:
        error = PermanentError("internal detail", safe_message="Model not found.")
        assert error.safe_message == "Model not found."

    def test_throttled_carries_retry_after(self) -> None:
        assert ThrottledError("slow down", retry_after_s=30.0).retry_after_s == 30.0

    def test_dependency_unavailable_names_the_dependency(self) -> None:
        error = DependencyUnavailableError("object-storage", "connection refused")
        assert error.dependency == "object-storage"
        assert error.details["dependency"] == "object-storage"
        assert error.failure_class is FailureClass.DEGRADED
        assert "object-storage" not in error.safe_message


class TestClock:
    def test_system_clock_is_timezone_aware_utc(self) -> None:
        """A naive datetime is how history becomes confidently wrong."""
        now = SystemClock().now()
        assert now.tzinfo is not None
        assert now.utcoffset() == UTC.utcoffset(None)

    def test_frozen_clock_satisfies_the_protocol(self) -> None:
        """Structural typing: a fake needs the right shape, not the right base class."""
        clock: Clock = FrozenClock()
        assert isinstance(clock.now(), datetime)

    def test_frozen_clock_does_not_move_on_its_own(self) -> None:
        clock = FrozenClock(datetime(2026, 8, 4, tzinfo=UTC))
        assert clock.now() == clock.now()

    def test_frozen_clock_advances_on_request(self) -> None:
        clock = FrozenClock(datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC))
        assert clock.advance(90) == datetime(2026, 8, 4, 12, 1, 30, tzinfo=UTC)
