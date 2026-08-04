"""Object storage section."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class StorageSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ZENITH_S3_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    endpoint: str = ""
    region: str = "us-east-1"
    access_key: str
    secret_key: str
    bucket_captures: str = "zenith-captures"
    bucket_assets: str = "zenith-assets"
    use_tls: bool = False

    @property
    def endpoint_url(self) -> str | None:
        """boto3 wants None, not "", to mean the AWS default endpoint."""
        return self.endpoint or None

    @property
    def buckets(self) -> tuple[str, ...]:
        return (self.bucket_captures, self.bucket_assets)
