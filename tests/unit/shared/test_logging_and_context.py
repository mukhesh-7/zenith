"""Structured logging, redaction, and correlation ids."""

from __future__ import annotations

import json

import pytest

from zenith.shared.observability.context import (
    UNSET,
    correlation_scope,
    get_correlation_id,
    new_correlation_id,
)
from zenith.shared.observability.logging import (
    configure_logging,
    get_logger,
    redact_mapping,
)


class TestCorrelationScope:
    def test_no_id_outside_a_scope(self) -> None:
        assert get_correlation_id() is None

    def test_scope_binds_and_releases(self) -> None:
        with correlation_scope() as correlation_id:
            assert get_correlation_id() == correlation_id
        assert get_correlation_id() is None

    def test_an_existing_id_is_adopted(self) -> None:
        """A trace must span process boundaries rather than restarting at each hop."""
        with correlation_scope("inbound-123") as correlation_id:
            assert correlation_id == "inbound-123"
            assert get_correlation_id() == "inbound-123"

    def test_nested_scopes_restore_the_outer_id(self) -> None:
        with correlation_scope("outer"):
            with correlation_scope("inner"):
                assert get_correlation_id() == "inner"
            assert get_correlation_id() == "outer"

    def test_scope_restores_after_an_exception(self) -> None:
        with pytest.raises(ValueError, match="boom"), correlation_scope("x"):
            raise ValueError("boom")
        assert get_correlation_id() is None

    def test_ids_are_unique(self) -> None:
        assert len({new_correlation_id() for _ in range(100)}) == 100


class TestRedaction:
    @pytest.mark.parametrize(
        "key",
        [
            "password",
            "api_key",
            "ZENITH_S3_SECRET_KEY",
            "authorization",
            "db_dsn",
            "access_key",
            "bot_token",
            "Credential",
        ],
    )
    def test_credential_shaped_keys_are_blanked(self, key: str) -> None:
        assert redact_mapping({key: "hunter2"})[key] != "hunter2"

    def test_ordinary_keys_survive(self) -> None:
        values = redact_mapping({"model": "claude", "count": 3})
        assert values == {"model": "claude", "count": 3}


class TestLogOutput:
    def test_every_line_carries_a_correlation_id(self, capsys: pytest.CaptureFixture[str]) -> None:
        configure_logging(level="info", json_output=True, service_name="test-role")
        log = get_logger("test")

        with correlation_scope("abc123"):
            log.info("something.happened", model="claude")

        line = json.loads(capsys.readouterr().out.strip())
        assert line["correlation_id"] == "abc123"
        assert line["event"] == "something.happened"
        assert line["model"] == "claude"
        assert line["service"] == "test-role"

    def test_lines_outside_a_scope_are_marked_not_dropped(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Startup and shutdown lines have no run to belong to; they still get logged."""
        configure_logging(level="info", json_output=True)
        get_logger("test").info("process.starting")

        assert json.loads(capsys.readouterr().out.strip())["correlation_id"] == UNSET

    def test_secrets_are_redacted_on_the_way_out(self, capsys: pytest.CaptureFixture[str]) -> None:
        configure_logging(level="info", json_output=True)
        get_logger("test").info("boot", api_key="sk-live-do-not-log-me")

        output = capsys.readouterr().out
        assert "sk-live-do-not-log-me" not in output

    def test_level_filtering_applies(self, capsys: pytest.CaptureFixture[str]) -> None:
        configure_logging(level="warning", json_output=True)
        log = get_logger("test")
        log.debug("invisible")
        log.warning("visible")

        output = capsys.readouterr().out
        assert "invisible" not in output
        assert "visible" in output

    def test_configuring_twice_does_not_duplicate_output(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_logging(level="info", json_output=True)
        configure_logging(level="info", json_output=True)
        get_logger("test").info("once")

        assert len(capsys.readouterr().out.strip().splitlines()) == 1
