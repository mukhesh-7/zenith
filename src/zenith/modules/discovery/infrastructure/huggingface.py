"""The Hugging Face models connector.

Rung 1 (official API) and trust tier T1 — the least fragile way to reach the richest
structured source of open-weight model metadata.

The order of operations in `poll` is the part that matters and is not negotiable:

    fetch bytes → store the capture → parse the stored capture

Never fetch-and-parse. A parser that reads a live response produces claims that cannot
be replayed when the parser is fixed, cannot be audited back to bytes, and cannot be
reproduced when they fail. → ADR-0013.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from zenith.modules.discovery.domain.discovered import DiscoveredItem
from zenith.modules.discovery.domain.source import SourceDescriptor
from zenith.platform.http.fetcher import Fetcher
from zenith.platform.storage.capture import ObjectStoreCaptureStore
from zenith.shared.kernel.errors import PermanentError
from zenith.shared.kernel.provenance import SourceRung, TrustTier
from zenith.shared.observability.logging import get_logger

_log = get_logger(__name__)

SOURCE_ID = "huggingface-models"
API_URL = "https://huggingface.co/api/models"

HUGGINGFACE_MODELS = SourceDescriptor(
    source_id=SOURCE_ID,
    display_name="Hugging Face — models",
    rung=SourceRung.API,
    trust_tier=TrustTier.OFFICIAL,
    egress_domain="huggingface.co",
    poll_interval_s=900,
    terms_url="https://huggingface.co/terms-of-service",
    requires_auth=False,
)


class HuggingFaceModelsConnector:
    """Lists recently created model repositories, newest first.

    Unauthenticated works and is what the local stack uses; a token raises the rate
    limit and reveals gated repositories, so one is used when configured.
    """

    def __init__(
        self,
        *,
        fetcher: Fetcher,
        captures: ObjectStoreCaptureStore,
        descriptor: SourceDescriptor = HUGGINGFACE_MODELS,
    ) -> None:
        self._fetcher = fetcher
        self._captures = captures
        self._descriptor = descriptor

    @property
    def descriptor(self) -> SourceDescriptor:
        return self._descriptor

    async def poll(self, *, limit: int) -> Sequence[DiscoveredItem]:
        params = {
            "sort": "createdAt",
            "direction": "-1",
            "limit": str(min(limit, 100)),
            # `full` carries tags, the config block and card data in the listing, which
            # turns one request into what would otherwise be one request per repository.
            "full": "true",
        }
        result = await self._fetcher.get_json_bytes(API_URL, params=params)

        # The capture is written before anything looks at the bytes.
        capture_ref = await self._captures.put(
            source_id=self._descriptor.source_id,
            payload=result.body,
            content_type=result.content_type,
        )

        stored = await self._captures.get(capture_ref)
        if stored is None:
            msg = f"capture {capture_ref} vanished immediately after being written"
            raise PermanentError(msg)

        return self._parse(stored, capture_ref=capture_ref)

    def _parse(self, payload: bytes, *, capture_ref: str) -> Sequence[DiscoveredItem]:
        try:
            decoded = json.loads(payload)
        except json.JSONDecodeError as exc:
            msg = f"{SOURCE_ID}: response was not JSON: {exc}"
            raise PermanentError(msg) from exc

        if not isinstance(decoded, list):
            msg = f"{SOURCE_ID}: expected a JSON array, got {type(decoded).__name__}"
            raise PermanentError(msg)

        items: list[DiscoveredItem] = []
        for entry in decoded:
            if not isinstance(entry, dict):
                continue
            parsed = self._parse_one(entry, capture_ref=capture_ref, payload=payload)
            if parsed is not None:
                items.append(parsed)
        return items

    def _parse_one(
        self, entry: dict[str, Any], *, capture_ref: str, payload: bytes
    ) -> DiscoveredItem | None:
        """One repository. A malformed entry is skipped, never guessed at.

        Skipping loses one row from one poll; inventing an id would attach every later
        observation to a model that does not exist.
        """
        repo_id = entry.get("id") or entry.get("modelId")
        if not isinstance(repo_id, str) or "/" not in repo_id:
            # A bare id with no owner is an unnamespaced legacy repository. It has no
            # provider, so the catalog could not attribute it.
            return None

        owner, _, repo_name = repo_id.partition("/")
        tags = tuple(str(tag) for tag in _as_list(entry.get("tags")) if isinstance(tag, str))
        card = _as_dict(entry.get("cardData"))
        config = _as_dict(entry.get("config"))

        return DiscoveredItem(
            external_id=repo_id,
            url=f"https://huggingface.co/{repo_id}",
            title=repo_id,
            payload_hash=ObjectStoreCaptureStore.digest(payload),
            capture_ref=capture_ref,
            owner=owner,
            repo_name=repo_name,
            event_time=_timestamp(entry.get("createdAt")),
            tags=tags,
            downloads=_non_negative_int(entry.get("downloads")),
            likes=_non_negative_int(entry.get("likes")),
            licence_raw=_licence(entry, card, tags),
            architecture=_architecture(config, entry),
            context_length=_context_length(config),
            parameters_total=None,
            is_private=bool(entry.get("private", False)),
            is_gated=bool(entry.get("gated", False)),
            has_base_model=_has_base_model(card, tags),
        )


def _as_list(raw: object) -> list[Any]:
    """`{"tags": null}` is not the same as a missing key.

    `dict.get("tags", [])` returns the default only when the key is *absent*; an
    explicit JSON null returns None and the caller iterates it. Sources emit null for
    "no data" constantly, so this distinction is a crash waiting for the first
    repository that uses it.
    """
    return list(raw) if isinstance(raw, list) else []


def _as_dict(raw: object) -> dict[str, Any]:
    """A nested block that is not an object is treated as absent, not as an error.

    Sources return `null`, `[]` and `""` for "no data" interchangeably, and a connector
    that raises on each variant is a connector that stops on the first odd repository.
    """
    return {str(key): value for key, value in raw.items()} if isinstance(raw, dict) else {}


def _timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        # Hugging Face emits RFC 3339 with a trailing Z, which fromisoformat only
        # accepts from 3.11 onward; the replace keeps it explicit either way.
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _non_negative_int(raw: object) -> int:
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    return 0


def _licence(entry: dict[str, Any], card: dict[str, Any], tags: tuple[str, ...]) -> str | None:
    for candidate in (card.get("license"), entry.get("license")):
        if isinstance(candidate, str) and candidate.strip():
            return candidate
        if isinstance(candidate, list) and candidate and isinstance(candidate[0], str):
            return candidate[0]
    # The listing frequently states the licence only as a `license:` tag.
    for tag in tags:
        if tag.startswith("license:"):
            return tag.removeprefix("license:")
    return None


def _architecture(config: dict[str, Any], entry: dict[str, Any]) -> str | None:
    architectures = config.get("architectures")
    if isinstance(architectures, list) and architectures and isinstance(architectures[0], str):
        return architectures[0]
    model_type = config.get("model_type")
    if isinstance(model_type, str) and model_type:
        return model_type
    library = entry.get("library_name")
    return library if isinstance(library, str) and library else None


def _context_length(config: dict[str, Any]) -> int | None:
    """Always None from this endpoint today — kept because the shape is right.

    The models API's `config` block carries only `architectures`, `model_type` and
    `tokenizer_config`. A real context length needs the repository's own `config.json`,
    which is one extra request per model and is Phase 6's job. Reading the keys here
    costs nothing and means the day the listing starts including them, it works.
    """
    for key in ("max_position_embeddings", "n_positions", "max_sequence_length", "seq_length"):
        value = config.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, int) and value > 0:
            return value
    return None


def _has_base_model(card: dict[str, Any], tags: tuple[str, ...]) -> bool:
    """A declared base model means this is derived from something that already exists."""
    if card.get("base_model"):
        return True
    return any(tag.startswith("base_model:") for tag in tags)
