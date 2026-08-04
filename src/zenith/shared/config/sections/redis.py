"""Redis section."""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class RedisSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_REDIS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    url: str
    # Streams are trimmed because the outbox holds the durable copy; without a cap an
    # unconsumed stream grows until Redis evicts something that mattered.
    stream_maxlen: int = Field(default=100_000, ge=1_000)
    socket_timeout_s: float = Field(default=5.0, gt=0, le=60)

    @field_validator("url")
    @classmethod
    def _must_be_redis_url(cls, value: str) -> str:
        if not value.startswith(("redis://", "rediss://", "unix://")):
            msg = "must start with redis://, rediss://, or unix://"
            raise ValueError(msg)
        return value
