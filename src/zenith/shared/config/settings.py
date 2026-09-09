"""Typed settings root.

Precedence: process environment, then `.env`, then defaults, then failure. Nothing
else in the codebase reads `os.environ`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from zenith.shared.config.sections.api import ApiSettings
from zenith.shared.config.sections.database import DatabaseSettings
from zenith.shared.config.sections.delivery import DeliverySettings
from zenith.shared.config.sections.discovery import DiscoverySettings
from zenith.shared.config.sections.observability import ObservabilitySettings
from zenith.shared.config.sections.redis import RedisSettings
from zenith.shared.config.sections.runtime import Environment, LogFormat, LogLevel, RuntimeSettings
from zenith.shared.config.sections.security import (
    LOCAL_PLACEHOLDER_SECRET,
    MIN_SECRET_LENGTH,
    SecuritySettings,
)
from zenith.shared.config.sections.storage import StorageSettings
from zenith.shared.config.sections.worker import WorkerSettings
from zenith.shared.kernel.errors import ConfigurationError
from zenith.shared.kernel.redaction import redact_setting

__all__ = [
    "Environment",
    "LogFormat",
    "LogLevel",
    "SettingView",
    "Settings",
    "load_settings",
]


@dataclass(frozen=True, slots=True)
class SettingView:
    """One setting as an operator reads it: the variable name, not the field name.

    `origin` answers the question that actually gets asked at 2am — "is this value
    coming from my environment or is it the default I forgot to override?" — which no
    amount of staring at the effective value can answer.
    """

    section: str
    variable: str
    value: str
    origin: Literal["env", "default"]
    required: bool

    @property
    def is_default(self) -> bool:
        return self.origin == "default"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    runtime: RuntimeSettings = Field(default_factory=RuntimeSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    discovery: DiscoverySettings = Field(default_factory=DiscoverySettings)
    delivery: DeliverySettings = Field(default_factory=DeliverySettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    api: ApiSettings = Field(default_factory=ApiSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    observability: ObservabilitySettings = Field(default_factory=ObservabilitySettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)

    @model_validator(mode="after")
    def _debug_is_local_only(self) -> Settings:
        if self.runtime.debug and self.runtime.env is not Environment.LOCAL:
            msg = f"ZENITH_DEBUG must be false when ZENITH_ENV={self.runtime.env.value}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _deployed_logs_are_structured(self) -> Settings:
        if self.runtime.env.is_deployed and self.runtime.log_format is not LogFormat.JSON:
            msg = (
                f"ZENITH_LOG_FORMAT must be json when ZENITH_ENV={self.runtime.env.value}; "
                "the console renderer is unparseable by a log collector"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _deployed_secrets_are_real(self) -> Settings:
        if not self.runtime.env.is_deployed:
            return self
        secret = self.security.api_key_hash_secret
        if secret == LOCAL_PLACEHOLDER_SECRET:
            msg = (
                "ZENITH_API_KEY_HASH_SECRET is still the example value; "
                "a defaulted secret is a published secret"
            )
            raise ValueError(msg)
        if len(secret) < MIN_SECRET_LENGTH:
            msg = (
                f"ZENITH_API_KEY_HASH_SECRET must be at least {MIN_SECRET_LENGTH} "
                f"characters; got {len(secret)}"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _deployed_storage_uses_tls(self) -> Settings:
        if self.runtime.env.is_deployed and not self.storage.use_tls:
            msg = f"ZENITH_S3_USE_TLS must be true when ZENITH_ENV={self.runtime.env.value}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _tracing_has_somewhere_to_go(self) -> Settings:
        obs = self.observability
        if obs.otel_enabled and not obs.otel_exporter_otlp_endpoint:
            msg = "ZENITH_OTEL_EXPORTER_OTLP_ENDPOINT is required when ZENITH_OTEL_ENABLED=true"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _lease_renews_before_it_expires(self) -> Settings:
        renew = self.worker.scheduler_lease_renew_s
        ttl = self.worker.scheduler_lease_ttl_s
        # Two renewals must fit inside the TTL, or one missed renewal expires the lease
        # while the leader is still running and a second scheduler starts firing.
        if renew * 2 >= ttl:
            msg = (
                f"ZENITH_SCHEDULER_LEASE_RENEW_S ({renew}) must be less than half of "
                f"ZENITH_SCHEDULER_LEASE_TTL_S ({ttl})"
            )
            raise ValueError(msg)
        return self

    @property
    def notify_channels(self) -> list[str]:
        """Which channels have credentials. Names only — never the credentials."""
        channels = []
        if self.delivery.enabled and self.delivery.telegram_configured:
            channels.append("telegram")
        if self.delivery.enabled and self.delivery.discord_webhook_url:
            channels.append("discord")
        if self.delivery.enabled and self.delivery.webhook_url:
            channels.append("webhook")
        return channels

    @property
    def json_logs(self) -> bool:
        return self.runtime.log_format is LogFormat.JSON

    def describe(self) -> dict[str, Any]:
        """Redacted summary, safe to log at boot: presence, never values."""
        return {
            "env": self.runtime.env.value,
            "log_level": self.runtime.log_level.value,
            "log_format": self.runtime.log_format.value,
            "debug": self.runtime.debug,
            "instance": self.runtime.service_instance,
            "db_pool_size": self.database.pool_size,
            "db_configured": bool(self.database.dsn),
            "redis_configured": bool(self.redis.url),
            "s3_endpoint": self.storage.endpoint or "aws-default",
            "s3_buckets": list(self.storage.buckets),
            # Not named "credentials": the log redactor blanks keys containing that.
            "s3_keys_present": bool(self.storage.access_key and self.storage.secret_key),
            "api_port": self.api.port,
            "health_port": self.worker.health_port,
            "metrics_enabled": self.observability.metrics_enabled,
            "otel_enabled": self.observability.otel_enabled,
            "egress_allowlist_size": len(self.security.egress_allowlist),
            "discovery_enabled": self.discovery.enabled,
            "discovery_autopoll": self.discovery.autopoll,
            "notify_channels": self.notify_channels,
        }

    def describe_full(self) -> tuple[SettingView, ...]:
        """Every setting, credentials removed, in declaration order.

        `describe()` is the boot log line: presence, never values, because it is
        shipped to a collector. This is the operator view, read by someone who already
        has shell or debug access and needs to know where the service is pointing.
        Locator values keep their host and lose their userinfo; everything else
        credential-shaped is blanked. → `shared.kernel.redaction`
        """
        views: list[SettingView] = []
        for section_name, (_, prefix) in _SECTIONS.items():
            section = getattr(self, section_name)
            provided = section.model_fields_set
            for field_name, field in type(section).model_fields.items():
                views.append(
                    SettingView(
                        section=section_name,
                        variable=f"{prefix}{field_name.upper()}",
                        value=redact_setting(field_name, getattr(section, field_name)),
                        origin="env" if field_name in provided else "default",
                        required=field.is_required(),
                    )
                )
        return tuple(views)


_SECTIONS: dict[str, tuple[type[BaseSettings], str]] = {
    "runtime": (RuntimeSettings, "ZENITH_"),
    "database": (DatabaseSettings, "ZENITH_DB_"),
    "discovery": (DiscoverySettings, "ZENITH_DISCOVERY_"),
    "delivery": (DeliverySettings, "ZENITH_NOTIFY_"),
    "redis": (RedisSettings, "ZENITH_REDIS_"),
    "storage": (StorageSettings, "ZENITH_S3_"),
    "api": (ApiSettings, "ZENITH_API_"),
    "security": (SecuritySettings, "ZENITH_"),
    "observability": (ObservabilitySettings, "ZENITH_"),
    "worker": (WorkerSettings, "ZENITH_"),
}


def load_settings() -> Settings:
    """Build the settings object, or raise with every bad variable named.

    Sections are validated individually and their failures collected, so one start
    reveals all of them rather than one restart per problem.
    """
    built: dict[str, Any] = {}
    problems: list[str] = []

    for name, (section_type, prefix) in _SECTIONS.items():
        try:
            built[name] = section_type()
        except ValidationError as exc:
            problems.extend(_describe(exc, prefix))

    if problems:
        raise ConfigurationError(_format(problems), safe_message="The service is misconfigured.")

    try:
        return Settings(
            runtime=built["runtime"],
            database=built["database"],
            discovery=built["discovery"],
            delivery=built["delivery"],
            redis=built["redis"],
            storage=built["storage"],
            api=built["api"],
            security=built["security"],
            observability=built["observability"],
            worker=built["worker"],
        )
    except ValidationError as exc:
        raise ConfigurationError(
            _format(_describe(exc, prefix=None)),
            safe_message="The service is misconfigured.",
        ) from exc


def _describe(exc: ValidationError, prefix: str | None) -> list[str]:
    lines: list[str] = []
    for error in exc.errors():
        message = error["msg"].removeprefix("Value error, ")
        location = ".".join(str(part) for part in error["loc"])
        if prefix and location:
            lines.append(f"  · {prefix}{location.upper()}: {message}")
        else:
            lines.append(f"  · {message}")
    return lines


def _format(problems: list[str]) -> str:
    return "\n".join(
        [
            "Invalid configuration — the process cannot start:",
            *problems,
            "",
            "Every variable is documented in .env.example.",
        ]
    )
