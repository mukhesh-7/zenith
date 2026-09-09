"""Turning a release into a message a person will actually read.

Formatting is domain logic, not an adapter's concern: what a notification *says* is a
product decision, and it must be identical on Telegram and Discord. Only the escaping
differs, and that lives with each adapter.

Pure string work — no SDK, no network, no template engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

# Below this, a context window is stated in full rather than rounded to "0K".
_CONTEXT_K_THRESHOLD: Final = 1000


@dataclass(frozen=True, slots=True)
class ReleaseSummary:
    """The facts a message is built from. Primitives, so delivery stays independent of
    the discovery and catalog modules (R4)."""

    name: str
    provider: str
    url: str | None = None
    parameters_total: int | None = None
    context_length: int | None = None
    licence: str | None = None
    architecture: str | None = None
    modalities: tuple[str, ...] = ()
    significance: str = "marginal"
    corroborations: int = 0
    sources: tuple[str, ...] = ()
    is_derivative: bool = False


def human_parameters(count: int | None) -> str | None:
    """`70000000000` → `70B`. None stays None — an unknown size is not "0B"."""
    if count is None or count <= 0:
        return None
    for threshold, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if count >= threshold:
            value = count / threshold
            rendered = f"{value:.1f}".rstrip("0").rstrip(".")
            return f"{rendered}{suffix}"
    return str(count)


def human_context(length: int | None) -> str | None:
    if length is None or length <= 0:
        return None
    if length >= _CONTEXT_K_THRESHOLD:
        return f"{length // 1000}K"
    return str(length)


def title_for(summary: ReleaseSummary) -> str:
    return f"New model: {summary.name}"


def facts_for(summary: ReleaseSummary) -> list[tuple[str, str]]:
    """The fields worth stating, omitting the ones we do not know.

    Absent fields are left out rather than printed as "unknown". A notification listing
    five unknowns reads as a broken system and trains people to ignore it.
    """
    facts: list[tuple[str, str]] = [("Provider", summary.provider)]

    if (params := human_parameters(summary.parameters_total)) is not None:
        facts.append(("Parameters", params))
    if (context := human_context(summary.context_length)) is not None:
        facts.append(("Context", f"{context} tokens"))
    if summary.architecture:
        facts.append(("Architecture", summary.architecture))
    if summary.licence:
        facts.append(("Licence", summary.licence))
    if summary.modalities:
        facts.append(("Modalities", ", ".join(summary.modalities)))
    if summary.corroborations > 1:
        facts.append(("Corroborated by", f"{summary.corroborations} independent sources"))
    return facts


def plain_body(summary: ReleaseSummary) -> str:
    """Channel-neutral text. Adapters add their own markup and escaping."""
    lines = [f"{label}: {value}" for label, value in facts_for(summary)]
    if summary.is_derivative:
        lines.append("Note: derived from an existing model")
    if summary.url:
        lines.append(summary.url)
    return "\n".join(lines)
