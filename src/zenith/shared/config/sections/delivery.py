"""Notification section.

Every channel is optional and off until credentials are supplied. A channel with no
credentials is skipped quietly rather than failing each cycle — nobody is obliged to use
Discord, and a stack that logs an error every fifteen minutes about a channel the
operator never wanted teaches people to ignore errors.
"""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ALLOWED_SIGNIFICANCE = ("noise", "marginal", "significant")


class DeliverySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_NOTIFY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    enabled: bool = True

    # Telegram: both halves are needed, and neither is useful alone.
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Discord and generic webhooks: the URL *is* the credential.
    discord_webhook_url: str = ""
    webhook_url: str = ""

    # The rule. Configuration rather than code, because "worth interrupting someone
    # for" changes with the feed's volume and must not need a deploy.
    min_significance: str = "significant"
    min_corroborations: int = Field(default=0, ge=0, le=10)
    include_derivatives: bool = False
    quiet: bool = False

    # A hard ceiling per cycle. A source that suddenly returns a thousand new models
    # must not turn into a thousand messages before anyone notices.
    max_per_cycle: int = Field(default=10, ge=1, le=100)

    @field_validator("min_significance")
    @classmethod
    def _known_significance(cls, value: str) -> str:
        lowered = value.strip().lower()
        if lowered not in _ALLOWED_SIGNIFICANCE:
            allowed = ", ".join(_ALLOWED_SIGNIFICANCE)
            msg = f"must be one of {allowed}; got {value!r}"
            raise ValueError(msg)
        return lowered

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def any_channel_configured(self) -> bool:
        return bool(self.telegram_configured or self.discord_webhook_url or self.webhook_url)
