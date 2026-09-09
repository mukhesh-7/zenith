"""Content-addressed raw capture.

The rule this exists to enforce: **no parser reads a network response directly, it
reads a capture** (ADR-0013). The bytes are stored first, keyed by their own hash, and
the parser is handed the stored copy.

Content addressing pays for itself three ways: identical payloads across fetches or
sources collapse to one object, a re-poll that changes nothing costs no storage, and a
capture reference is verifiable — the key *is* the checksum, so a corrupted object
cannot masquerade as the original.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import TYPE_CHECKING

from botocore.exceptions import BotoCoreError, ClientError

from zenith.shared.kernel.errors import DependencyUnavailableError
from zenith.shared.observability.logging import get_logger

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

_log = get_logger(__name__)

_NOT_FOUND = 404


class ObjectStoreCaptureStore:
    """Stores fetched payloads in the captures bucket, addressed by content hash."""

    def __init__(self, client: S3Client, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    @staticmethod
    def digest(payload: bytes) -> str:
        return hashlib.sha256(payload).hexdigest()

    def key_for(self, source_id: str, digest: str) -> str:
        # Two hex characters of fan-out: object stores list far better when keys are not
        # all siblings, and grouping by source keeps a takedown or a retention sweep
        # scoped to one source rather than to everything.
        return f"{source_id}/{digest[:2]}/{digest}.json"

    async def put(self, *, source_id: str, payload: bytes, content_type: str | None) -> str:
        """Store the payload and return its capture reference.

        Idempotent by construction: the same bytes produce the same key, so a re-fetch
        overwrites an identical object rather than accumulating duplicates.
        """
        digest = self.digest(payload)
        key = self.key_for(source_id, digest)
        try:
            await asyncio.to_thread(
                self._client.put_object,
                Bucket=self._bucket,
                Key=key,
                Body=payload,
                ContentType=content_type or "application/octet-stream",
                Metadata={"source": source_id, "sha256": digest},
            )
        except (BotoCoreError, ClientError) as exc:
            raise DependencyUnavailableError(
                "object-storage", f"could not store capture for {source_id}"
            ) from exc
        _log.debug("capture.stored", source=source_id, key=key, bytes=len(payload))
        return key

    async def get(self, capture_ref: str) -> bytes | None:
        """Read a capture back. Returns None when it is gone, rather than raising:
        retention deletes old captures by design, and a missing one is a fact about the
        past, not a failure of the present."""
        try:
            response = await asyncio.to_thread(
                self._client.get_object, Bucket=self._bucket, Key=capture_ref
            )
        except ClientError as exc:
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status == _NOT_FOUND:
                return None
            raise DependencyUnavailableError(
                "object-storage", f"could not read capture {capture_ref}"
            ) from exc
        except BotoCoreError as exc:
            raise DependencyUnavailableError(
                "object-storage", "object storage is unreachable"
            ) from exc
        body: bytes = await asyncio.to_thread(response["Body"].read)
        return body
