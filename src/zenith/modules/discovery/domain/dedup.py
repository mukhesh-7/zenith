"""Deciding that two announcements describe the same release.

The rule the vault states and this module obeys: **strong identifiers first, fuzzy
matching last and never authoritative alone.** A wrong merge is silent and corrupts
every downstream comparison, so this function is allowed to under-merge (producing two
releases for one event, which a human can see and fix) and is not allowed to guess.
"""

from __future__ import annotations

import re
from typing import Final

# Trailing qualifiers that describe a packaging of a model rather than a different model.
_NOISE_SEGMENTS: Final[tuple[str, ...]] = (
    "instruct",
    "chat",
    "it",
    "base",
    "hf",
    "preview",
    "beta",
    "alpha",
)
_SEPARATORS: Final = re.compile(r"[-_.\s/]+")


def dedup_key_for_repository(owner: str, name: str) -> str:
    """A strong identifier: the source's own namespaced repository id.

    Two sources pointing at the same Hugging Face repository are describing the same
    thing, with no inference involved. This is the only key this slice issues.
    """
    return f"repo:{owner.strip().lower()}/{name.strip().lower()}"


def normalised_model_key(name: str) -> str:
    """A weaker key for cross-source matching: `Llama-3.1-8B-Instruct` → `llama-3.1-8b`.

    Returned for inspection and comparison, never used on its own to merge. It exists so
    a later phase can *propose* a merge for review; promoting it to authoritative is the
    failure mode this module is written to avoid.
    """
    tail = name.rsplit("/", 1)[-1].lower()
    segments = [seg for seg in _SEPARATORS.split(tail) if seg]
    while segments and segments[-1] in _NOISE_SEGMENTS:
        segments.pop()
    return "-".join(segments)
