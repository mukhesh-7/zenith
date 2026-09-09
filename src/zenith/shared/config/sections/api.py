"""HTTP API section."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ApiSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_API_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    host: str = "0.0.0.0"  # noqa: S104
    port: int = Field(default=8000, ge=1, le=65535)
    root_path: str = ""
    cors_origins: str = ""
    rate_limit_per_minute: int = Field(default=600, ge=1)
    request_timeout_s: int = Field(default=30, ge=1, le=300)

    # The read-only operator console at /ops. On by default because it shows nothing
    # /health/dependencies does not already serve; a setting so it can be turned off
    # on an edge-exposed deployment without turning off the health checks with it.
    ops_console: bool = True

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        # Kept as a string in the environment: a list-typed setting makes
        # pydantic-settings expect JSON in the variable.
        return tuple(origin.strip() for origin in self.cors_origins.split(",") if origin.strip())
