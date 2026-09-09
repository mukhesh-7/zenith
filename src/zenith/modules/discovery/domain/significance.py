"""Deciding whether a discovered artifact is worth the rest of the pipeline.

This is the filter the Hugging Face connector cannot run without. Volume is that
source's defining problem: thousands of quantisations, LoRA adapters, merges and
re-uploads appear every day, and each one is a real repository with a real timestamp
that looks exactly like a release to a naive parser. Without this, one connector floods
every downstream stage and the feed becomes unreadable.

The filter is deliberately conservative in one direction: it is far worse to discard a
genuine frontier release than to let a derivative through. Everything it rejects is
still persisted with its reason — a rejected announcement is a record, not a deletion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Significance(StrEnum):
    SIGNIFICANT = "significant"
    MARGINAL = "marginal"
    NOISE = "noise"

    @property
    def should_process(self) -> bool:
        """Marginal items are kept and processed; noise is kept and not processed."""
        return self is not Significance.NOISE


# Quantisation and serving-format derivatives. These are re-encodings of a model that
# already exists, not new models, and they outnumber originals by an order of magnitude.
_FORMAT_MARKERS: Final[tuple[str, ...]] = (
    "gguf",
    "awq",
    "gptq",
    "exl2",
    "exllama",
    "mlx",
    "onnx",
    "openvino",
    "tensorrt",
    "ggml",
    "bnb-4bit",
    "bnb-8bit",
    "4bit",
    "8bit",
    "int4",
    "int8",
    "fp8",
    "w4a16",
    "quantized",
    "quantised",
    "-imatrix",
)

# Parameter-efficient adapters: weights that only mean anything on top of a base model.
_ADAPTER_MARKERS: Final[tuple[str, ...]] = ("lora", "qlora", "adapter", "peft")

# Community recombinations of existing models.
_MERGE_MARKERS: Final[tuple[str, ...]] = ("merge", "slerp", "frankenmerge", "passthrough")

_DISTILL_MARKERS: Final[tuple[str, ...]] = ("distill", "-tiny-random", "test-model")

# Engagement floors. A genuinely new model from an unknown org starts at zero, so these
# can never be the *only* reason something is significant — they only rescue an item the
# structural rules would otherwise call noise.
_STRONG_DOWNLOADS: Final = 10_000
_STRONG_LIKES: Final = 100
_MARGINAL_DOWNLOADS: Final = 500
_MARGINAL_LIKES: Final = 10

_TOKEN_SPLIT: Final = re.compile(r"[-_./\s]+")

# Short markers must match a whole token: "4bit" as a substring would also fire on
# "24bit-audio". Long ones may match inside a token, where run-together naming is common.
_SUBSTRING_MATCH_MIN_LEN: Final = 5

_SIGNIFICANT_THRESHOLD: Final = 0.6
_MARGINAL_THRESHOLD: Final = 0.45


@dataclass(frozen=True, slots=True)
class SignificanceVerdict:
    """The decision plus why, because a filter nobody can interrogate is a filter
    nobody will trust when it drops something it should not have."""

    significance: Significance
    score: float
    reasons: tuple[str, ...]
    is_derivative: bool = False
    """True when the artifact is a re-encoding, adapter or merge of an existing model.

    Kept separate from the verdict because a *popular* derivative is still worth
    recording — it just must not be presented as a new model."""

    @property
    def should_process(self) -> bool:
        return self.significance.should_process


@dataclass(frozen=True, slots=True)
class SignificanceSignals:
    """Everything the filter is allowed to look at.

    A plain value object rather than the raw payload, so the rule is testable without a
    fixture and the connector decides what maps onto what.
    """

    name: str
    tags: tuple[str, ...] = ()
    downloads: int = 0
    likes: int = 0
    has_base_model: bool = False
    is_private: bool = False
    is_gated: bool = False


def _tokens(text: str) -> set[str]:
    return {token for token in _TOKEN_SPLIT.split(text.lower()) if token}


def _matches(haystack: str, tokens: set[str], markers: tuple[str, ...]) -> str | None:
    for marker in markers:
        if marker in tokens or (marker.startswith("-") and marker[1:] in haystack):
            return marker
        if len(marker) >= _SUBSTRING_MATCH_MIN_LEN and marker in haystack:
            return marker
    return None


def _detect_derivative(haystack: str, tokens: set[str]) -> str | None:
    """Name the structural reason this is a derivative, or None if it is not one."""
    for label, markers in (
        ("quantisation/format derivative", _FORMAT_MARKERS),
        ("adapter weights", _ADAPTER_MARKERS),
        ("community merge", _MERGE_MARKERS),
        ("distillation or test artifact", _DISTILL_MARKERS),
    ):
        hit = _matches(haystack, tokens, markers)
        if hit is not None:
            return f"{label} ({hit})"
    return None


def _engagement(signals: SignificanceSignals) -> tuple[float, str, bool]:
    """Returns (score delta, reason, is_strong)."""
    if signals.downloads >= _STRONG_DOWNLOADS or signals.likes >= _STRONG_LIKES:
        reason = f"strong engagement ({signals.downloads} downloads, {signals.likes} likes)"
        return 0.3, reason, True
    if signals.downloads >= _MARGINAL_DOWNLOADS or signals.likes >= _MARGINAL_LIKES:
        reason = f"some engagement ({signals.downloads} downloads, {signals.likes} likes)"
        return 0.1, reason, False
    return 0.0, "little engagement yet", False


def _grade(score: float, *, derivative: bool, private: bool, strong: bool) -> Significance:
    """Turn a score into a verdict, with the structural overrides applied first."""
    if private:
        return Significance.NOISE
    if derivative:
        # Engagement cannot rescue a structural derivative into significance; the most it
        # can do is keep it visible as marginal. A popular mirror is still a mirror.
        return Significance.MARGINAL if strong else Significance.NOISE
    if score >= _SIGNIFICANT_THRESHOLD:
        return Significance.SIGNIFICANT
    if score >= _MARGINAL_THRESHOLD:
        return Significance.MARGINAL
    return Significance.NOISE


def classify(signals: SignificanceSignals) -> SignificanceVerdict:
    """Score an artifact and decide whether the pipeline should process it.

    Structural evidence dominates engagement: a repository whose *name* says `GGUF` is a
    re-encoding no matter how popular it is, and popularity is exactly what a mirror of a
    famous model accumulates.
    """
    haystack = signals.name.lower()
    tokens = _tokens(signals.name) | {tag.lower() for tag in signals.tags}
    reasons: list[str] = []
    score = 0.5

    derivative = _detect_derivative(haystack, tokens)
    if derivative is not None:
        reasons.append(derivative)
        score -= 0.4

    if signals.has_base_model:
        reasons.append("declares a base model, so it is derived from an existing one")
        score -= 0.2

    if signals.is_private:
        reasons.append("private repository")
        score -= 0.5

    delta, engagement_reason, strong = _engagement(signals)
    score += delta
    reasons.append(engagement_reason)

    if signals.is_gated:
        # Gating costs the publisher something, so it correlates with a real release.
        reasons.append("gated repository, which implies a deliberate publisher")
        score += 0.1

    score = max(0.0, min(1.0, score))
    significance = _grade(
        score, derivative=derivative is not None, private=signals.is_private, strong=strong
    )
    return SignificanceVerdict(
        significance=significance,
        score=score,
        reasons=tuple(reasons),
        is_derivative=derivative is not None,
    )
