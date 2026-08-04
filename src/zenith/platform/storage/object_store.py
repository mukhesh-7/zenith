"""Object storage client, bucket bootstrap, and health probe.

boto3 is synchronous, so every call is pushed to a worker thread. Storage traffic is
rare compared to the database and the queue, and one S3 implementation is worth more
than saving the thread hop. What must not happen is a blocking call on the event loop.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from zenith.shared.config.sections.storage import StorageSettings
from zenith.shared.kernel.errors import DependencyUnavailableError
from zenith.shared.kernel.health import DependencyHealth
from zenith.shared.observability.logging import get_logger

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

_log = get_logger(__name__)

_FORBIDDEN = 403
_NOT_FOUND = 404


def create_object_store(settings: StorageSettings) -> S3Client:
    """Path-style addressing is required by MinIO: virtual-host addressing would
    resolve `bucket.minio` in DNS, which does not exist inside a container network."""
    client: S3Client = boto3.client(
        "s3",
        endpoint_url=settings.endpoint_url,
        region_name=settings.region,
        aws_access_key_id=settings.access_key,
        aws_secret_access_key=settings.secret_key,
        use_ssl=settings.use_tls,
        config=BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 3, "mode": "standard"},
            connect_timeout=5,
            read_timeout=30,
        ),
    )
    return client


async def ensure_buckets(client: S3Client, buckets: tuple[str, ...]) -> None:
    """Idempotent. Run by the migrator, not by serving processes, which would race on a
    rolling deploy."""
    for bucket in buckets:
        try:
            await asyncio.to_thread(client.head_bucket, Bucket=bucket)
        except ClientError as exc:
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status not in (_FORBIDDEN, _NOT_FOUND):
                raise DependencyUnavailableError(
                    "object-storage", f"could not inspect bucket {bucket}"
                ) from exc
            if status == _FORBIDDEN:
                raise DependencyUnavailableError(
                    "object-storage",
                    f"bucket {bucket} exists but is not accessible with these credentials",
                ) from exc
            await asyncio.to_thread(client.create_bucket, Bucket=bucket)
            _log.info("storage.bucket.created", bucket=bucket)
        except BotoCoreError as exc:
            raise DependencyUnavailableError(
                "object-storage", "object storage is unreachable"
            ) from exc


class ObjectStoreProbe:
    def __init__(
        self,
        client: S3Client,
        buckets: tuple[str, ...],
        *,
        name: str = "object-storage",
    ) -> None:
        self._client = client
        self._buckets = buckets
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    async def check(self) -> DependencyHealth:
        started = time.monotonic()
        try:
            for bucket in self._buckets:
                await asyncio.to_thread(self._client.head_bucket, Bucket=bucket)
        except Exception as exc:  # noqa: BLE001
            _log.warning("health.storage.failed", error=str(exc))
            return DependencyHealth.failed(
                self._name,
                detail=type(exc).__name__,
                latency_ms=round((time.monotonic() - started) * 1000, 2),
            )
        return DependencyHealth.ok(self._name, round((time.monotonic() - started) * 1000, 2))
