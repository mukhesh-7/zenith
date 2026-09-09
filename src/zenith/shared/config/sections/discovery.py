"""Discovery section.

The token is optional and the connector works without one. Unauthenticated Hugging
Face requests are rate-limited and hide gated repositories, which is acceptable for a
local bring-up and not for a deployment that wants complete coverage.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class DiscoverySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_DISCOVERY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    enabled: bool = True
    # Off by default: a scheduler that starts polling the public internet the moment
    # someone runs `make up` is a surprise, and surprises involving outbound traffic are
    # the kind people are entitled to opt into.
    autopoll: bool = False
    page_size: int = Field(default=50, ge=1, le=100)
    rate_limit_per_minute: int = Field(default=30, ge=1, le=600)
    timeout_s: float = Field(default=20.0, gt=0, le=120)
    huggingface_token: str = ""
    # Sources ask to be identified. A contactable agent string is the difference between
    # a source rate-limiting us and a source blocking us.
    user_agent: str = "zenith/0.3 (+https://github.com/zenith-platform/zenith)"
