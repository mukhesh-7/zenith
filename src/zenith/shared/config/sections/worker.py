"""Background role section."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    health_port: int = Field(default=8001, ge=1, le=65535)
    shutdown_grace_s: float = Field(default=30.0, gt=0, le=300)
    scheduler_lease_ttl_s: int = Field(default=30, ge=2, le=600)
    scheduler_lease_renew_s: int = Field(default=10, ge=1, le=300)
