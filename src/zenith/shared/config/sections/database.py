"""Database section."""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ASYNC_DRIVER_PREFIX = "postgresql+asyncpg://"


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_DB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    dsn: str
    pool_size: int = Field(default=10, ge=1, le=100)
    pool_max_overflow: int = Field(default=5, ge=0, le=100)
    pool_timeout_s: int = Field(default=30, ge=1, le=300)
    statement_timeout_ms: int = Field(default=30_000, ge=100)
    echo: bool = False

    @field_validator("dsn")
    @classmethod
    def _must_be_async_driver(cls, value: str) -> str:
        """A sync DSN silently selects psycopg and blocks the event loop, which surfaces
        as a latency cliff under load rather than an error."""
        if not value.startswith(_ASYNC_DRIVER_PREFIX):
            msg = (
                f"must use the async driver ({_ASYNC_DRIVER_PREFIX}...); "
                f"got {value.split('://', 1)[0]}://"
            )
            raise ValueError(msg)
        return value
