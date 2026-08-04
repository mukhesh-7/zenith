"""Security section."""

from __future__ import annotations

from typing import Final

from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_PLACEHOLDER_SECRET: Final = "local-development-only-not-a-secret"  # noqa: S105
MIN_SECRET_LENGTH: Final = 32


class SecuritySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    api_key_hash_secret: str = LOCAL_PLACEHOLDER_SECRET
    allowed_egress_domains: str = ""

    @property
    def egress_allowlist(self) -> frozenset[str]:
        """Empty means nothing is allowed, not everything."""
        return frozenset(
            domain.strip().lower()
            for domain in self.allowed_egress_domains.split(",")
            if domain.strip()
        )
