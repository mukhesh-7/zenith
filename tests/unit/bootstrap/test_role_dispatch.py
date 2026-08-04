"""Role dispatch — the one-image-many-roles mechanism."""

from __future__ import annotations

import pytest

from zenith.__main__ import EXIT_CONFIG, EXIT_OK, EXIT_USAGE, main
from zenith.bootstrap.roles import Role, WorkerKind


class TestRoleParsing:
    def test_no_arguments_prints_usage(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main([]) == EXIT_USAGE
        assert "usage: zenith <role>" in capsys.readouterr().err

    def test_unknown_role_is_a_usage_error(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["frobnicate"]) == EXIT_USAGE
        assert "unknown role: frobnicate" in capsys.readouterr().err

    def test_version_prints_and_exits_clean(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["version"]) == EXIT_OK
        assert capsys.readouterr().out.startswith("zenith ")

    def test_worker_requires_a_kind(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["worker"]) == EXIT_USAGE
        assert "worker requires a kind" in capsys.readouterr().err

    def test_unknown_worker_kind_lists_the_valid_ones(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["worker", "nonsense"]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert "unknown worker kind" in err
        for kind in WorkerKind:
            assert kind.value in err


class TestConfigurationFailsBeforeAnythingIsBuilt:
    def test_bad_configuration_exits_with_ex_config(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """78 (EX_CONFIG), not 1. An orchestrator restarting a container that exited
        78 will restart it forever — the distinct code makes that visible as
        misconfiguration rather than as a crash loop."""
        monkeypatch.delenv("ZENITH_DB_DSN", raising=False)

        assert main(["api"]) == EXIT_CONFIG

        err = capsys.readouterr().err
        assert "ZENITH_DB_DSN" in err
        assert ".env.example" in err

    def test_configuration_is_checked_before_the_role_runs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`api` would otherwise bind a port. It never gets that far."""
        monkeypatch.delenv("ZENITH_REDIS_URL", raising=False)
        assert main(["scheduler"]) == EXIT_CONFIG


class TestRoleProperties:
    def test_serving_roles_are_long_running(self) -> None:
        assert Role.API.is_long_running
        assert Role.WORKER.is_long_running
        assert Role.SCHEDULER.is_long_running

    def test_run_to_completion_roles_are_not(self) -> None:
        """They must not install signal handlers or serve health checks."""
        assert not Role.MIGRATE.is_long_running
        assert not Role.ADMIN.is_long_running

    def test_every_worker_kind_has_a_distinct_value(self) -> None:
        values = [kind.value for kind in WorkerKind]
        assert len(values) == len(set(values)) == 5
