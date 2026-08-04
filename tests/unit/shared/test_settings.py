"""Configuration validation.

These are the tests for "fail fast at boot". Each one asserts that a specific
production incident is now a startup error instead.
"""

from __future__ import annotations

from typing import Any

import pytest

from zenith.shared.config.sections.runtime import Environment, LogFormat
from zenith.shared.config.settings import Settings, load_settings
from zenith.shared.kernel.errors import ConfigurationError


class TestValidConfiguration:
    def test_local_defaults_load(self, settings: Settings) -> None:
        assert settings.runtime.env is Environment.LOCAL
        assert settings.database.pool_size == 10
        assert settings.storage.buckets == ("zenith-captures", "zenith-assets")

    def test_settings_are_frozen(self, settings: Settings) -> None:
        """The configuration cannot drift while the process runs."""
        with pytest.raises(Exception, match="frozen|immutable"):
            settings.runtime.debug = True  # type: ignore[misc]


class TestRequiredValues:
    def test_missing_dsn_is_fatal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ZENITH_DB_DSN", raising=False)
        with pytest.raises(ConfigurationError) as exc:
            load_settings()
        assert "ZENITH_DB_DSN" in exc.value.message

    def test_missing_s3_credentials_are_fatal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ZENITH_S3_SECRET_KEY", raising=False)
        with pytest.raises(ConfigurationError) as exc:
            load_settings()
        assert "ZENITH_S3_SECRET_KEY" in exc.value.message

    def test_error_names_every_bad_variable_at_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """One restart should reveal every problem, not the first one."""
        monkeypatch.delenv("ZENITH_DB_DSN", raising=False)
        monkeypatch.delenv("ZENITH_REDIS_URL", raising=False)
        with pytest.raises(ConfigurationError) as exc:
            load_settings()
        assert "ZENITH_DB_DSN" in exc.value.message
        assert "ZENITH_REDIS_URL" in exc.value.message

    def test_error_message_is_safe_to_return(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("ZENITH_DB_DSN", raising=False)
        with pytest.raises(ConfigurationError) as exc:
            load_settings()
        assert exc.value.safe_message == "The service is misconfigured."


class TestDriverValidation:
    def test_sync_driver_is_rejected(self, make_settings: Any) -> None:
        """A blocking driver is a latency cliff under load, not an error — so it is
        refused where the message can explain itself."""
        with pytest.raises(Exception, match="async driver"):
            make_settings(ZENITH_DB_DSN="postgresql://zenith:zenith@localhost:5432/zenith")

    def test_non_redis_url_is_rejected(self, make_settings: Any) -> None:
        with pytest.raises(Exception, match="redis://"):
            make_settings(ZENITH_REDIS_URL="http://localhost:6379")


class TestDeployedEnvironmentRules:
    """Rules that apply only where the consequences are real."""

    def test_debug_is_refused_in_production(self, make_settings: Any) -> None:
        with pytest.raises(Exception, match="ZENITH_DEBUG"):
            make_settings(
                ZENITH_ENV="production",
                ZENITH_DEBUG="true",
                ZENITH_S3_USE_TLS="true",
                ZENITH_API_KEY_HASH_SECRET="x" * 40,
            )

    def test_console_logs_are_refused_in_production(self, make_settings: Any) -> None:
        with pytest.raises(Exception, match="ZENITH_LOG_FORMAT"):
            make_settings(
                ZENITH_ENV="production",
                ZENITH_LOG_FORMAT="console",
                ZENITH_S3_USE_TLS="true",
                ZENITH_API_KEY_HASH_SECRET="x" * 40,
            )

    def test_placeholder_secret_is_refused_in_production(self, make_settings: Any) -> None:
        """The .env.example value must never survive into a deployed environment."""
        with pytest.raises(Exception, match="published secret"):
            make_settings(ZENITH_ENV="production", ZENITH_S3_USE_TLS="true")

    def test_short_secret_is_refused_in_production(self, make_settings: Any) -> None:
        with pytest.raises(Exception, match="at least 32"):
            make_settings(
                ZENITH_ENV="production",
                ZENITH_S3_USE_TLS="true",
                ZENITH_API_KEY_HASH_SECRET="too-short",
            )

    def test_plaintext_storage_is_refused_in_production(self, make_settings: Any) -> None:
        with pytest.raises(Exception, match="ZENITH_S3_USE_TLS"):
            make_settings(
                ZENITH_ENV="production",
                ZENITH_S3_USE_TLS="false",
                ZENITH_API_KEY_HASH_SECRET="x" * 40,
            )

    def test_a_valid_production_configuration_loads(self, make_settings: Any) -> None:
        """The rules must not be so strict that nothing valid passes them."""
        settings = make_settings(
            ZENITH_ENV="production",
            ZENITH_DEBUG="false",
            ZENITH_LOG_FORMAT="json",
            ZENITH_S3_USE_TLS="true",
            ZENITH_API_KEY_HASH_SECRET="x" * 40,
        )
        assert settings.runtime.env.is_deployed
        assert settings.json_logs

    def test_local_tolerates_the_placeholder(self, settings: Settings) -> None:
        assert settings.runtime.env is Environment.LOCAL
        assert settings.runtime.log_format is LogFormat.JSON


class TestTracingRules:
    def test_tracing_without_a_collector_is_refused(self, make_settings: Any) -> None:
        """Spans buffered with nowhere to go are silently dropped."""
        with pytest.raises(Exception, match="OTEL_EXPORTER_OTLP_ENDPOINT"):
            make_settings(
                ZENITH_OTEL_ENABLED="true",
                ZENITH_OTEL_EXPORTER_OTLP_ENDPOINT="",
            )

    def test_tracing_with_a_collector_loads(self, make_settings: Any) -> None:
        settings = make_settings(
            ZENITH_OTEL_ENABLED="true",
            ZENITH_OTEL_EXPORTER_OTLP_ENDPOINT="http://otel:4317",
        )
        assert settings.observability.otel_enabled


class TestSchedulerLeaseRules:
    def test_renewal_must_fit_twice_inside_the_ttl(self, make_settings: Any) -> None:
        """One missed renewal must not be able to hand the lease to a second scheduler."""
        with pytest.raises(Exception, match="less than half"):
            make_settings(
                ZENITH_SCHEDULER_LEASE_TTL_S="30",
                ZENITH_SCHEDULER_LEASE_RENEW_S="20",
            )

    def test_a_safe_margin_loads(self, make_settings: Any) -> None:
        settings = make_settings(
            ZENITH_SCHEDULER_LEASE_TTL_S="30",
            ZENITH_SCHEDULER_LEASE_RENEW_S="10",
        )
        assert settings.worker.scheduler_lease_renew_s * 2 < settings.worker.scheduler_lease_ttl_s


class TestDerivedViews:
    def test_cors_origins_are_split(self, make_settings: Any) -> None:
        settings = make_settings(ZENITH_API_CORS_ORIGINS="https://a.example, https://b.example ,")
        assert settings.api.allowed_origins == ("https://a.example", "https://b.example")

    def test_no_origins_means_none_allowed(self, settings: Settings) -> None:
        """Not 'all origins' — a machine-to-machine API defaults closed."""
        assert settings.api.allowed_origins == ()

    def test_egress_allowlist_is_normalised(self, make_settings: Any) -> None:
        settings = make_settings(ZENITH_ALLOWED_EGRESS_DOMAINS="API.GitHub.com, huggingface.co")
        assert settings.security.egress_allowlist == frozenset({"api.github.com", "huggingface.co"})

    def test_empty_allowlist_denies_everything(self, settings: Settings) -> None:
        assert settings.security.egress_allowlist == frozenset()

    def test_empty_s3_endpoint_becomes_none(self, make_settings: Any) -> None:
        """boto3 wants None, not '', to mean 'the AWS default endpoint'."""
        settings = make_settings(ZENITH_S3_ENDPOINT="")
        assert settings.storage.endpoint_url is None


class TestDescribe:
    def test_describe_reports_presence_not_values(self, settings: Settings) -> None:
        """The boot log must be useful without being a credential dump."""
        described = settings.describe()
        serialised = str(described)

        assert described["db_configured"] is True
        assert described["s3_keys_present"] is True

        assert "test-secret" not in serialised
        assert "zenith:zenith" not in serialised
        assert "local-development-only-not-a-secret" not in serialised
