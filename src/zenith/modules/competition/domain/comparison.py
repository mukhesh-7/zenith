"""Comparing models on their metadata.

**This compares specifications, not quality.** No benchmark has been ingested yet, so
nothing here knows which model is *better* — only which has more parameters, a longer
context, or a more permissive licence. Presenting a spec comparison as a verdict is the
failure this module is written to avoid, so it never emits a winner: it emits values,
marks which differ, and says plainly where the data is missing.

Where a field is absent for some models, the row is marked `incomparable` rather than
being silently treated as zero. "We do not know" and "it is small" are different facts,
and conflating them is how a comparison becomes a lie.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final


class Direction(StrEnum):
    """Whether more is conventionally *more*, not whether more is better.

    A 70B model is not better than a 7B one — it is larger, and larger costs more to
    run. The UI uses this only to point an arrow, never to declare a winner.
    """

    HIGHER = "higher"
    LOWER = "lower"
    NEUTRAL = "neutral"


@dataclass(frozen=True, slots=True)
class ComparisonCell:
    canonical_id: str
    value: str | None
    raw: float | None = None
    is_extreme: bool = False
    """True when this cell holds the highest (or lowest) value in a directional row —
    a fact about the numbers, not an endorsement."""


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    field_name: str
    label: str
    cells: tuple[ComparisonCell, ...]
    direction: Direction = Direction.NEUTRAL
    differs: bool = False
    incomparable_reason: str | None = None

    @property
    def comparable(self) -> bool:
        """True when every model in the set has a value for this field."""
        return self.incomparable_reason is None

    @property
    def known_count(self) -> int:
        return sum(1 for cell in self.cells if cell.value is not None)

    @property
    def wholly_unknown(self) -> bool:
        """No model declares it — different from "some do", and said differently."""
        return self.known_count == 0


@dataclass(frozen=True, slots=True)
class ComparisonSubject:
    """One model in the comparison, reduced to primitives so competition stays
    independent of the catalog module (R4)."""

    canonical_id: str
    name: str
    provider: str
    parameters_total: int | None = None
    context_length: int | None = None
    licence: str | None = None
    architecture: str | None = None
    family: str | None = None
    input_modalities: tuple[str, ...] = ()
    output_modalities: tuple[str, ...] = ()
    release_date: str | None = None
    downloads: int | None = None
    likes: int | None = None
    completeness: float = 0.0
    source_url: str | None = None


@dataclass(frozen=True, slots=True)
class Comparison:
    subjects: tuple[ComparisonSubject, ...]
    rows: tuple[ComparisonRow, ...] = field(default_factory=tuple)
    caveats: tuple[str, ...] = field(default_factory=tuple)

    @property
    def comparable_rows(self) -> int:
        return sum(1 for row in self.rows if row.comparable)

    @property
    def differing_rows(self) -> int:
        return sum(1 for row in self.rows if row.differs and row.comparable)


MIN_SUBJECTS: Final = 2
MAX_SUBJECTS: Final = 6

# Below this share of comparison-relevant fields, a model is called out as sparse so a
# reader does not mistake absent data for a meaningful difference.
_SPARSE_COMPLETENESS: Final = 0.5


def _numeric_row(
    field_name: str,
    label: str,
    subjects: Sequence[ComparisonSubject],
    getter: str,
    direction: Direction,
    render: object = None,
) -> ComparisonRow:
    values = [(s.canonical_id, getattr(s, getter)) for s in subjects]
    known = [(cid, v) for cid, v in values if v is not None]

    if not known:
        return ComparisonRow(
            field_name=field_name,
            label=label,
            cells=tuple(ComparisonCell(cid, None) for cid, _ in values),
            direction=direction,
            incomparable_reason="no model in this set declares it",
        )

    if len(known) < len(values):
        reason = f"missing for {len(values) - len(known)} of {len(values)} models"
    else:
        reason = None

    best = max(v for _, v in known) if direction is Direction.HIGHER else min(v for _, v in known)
    formatter = render if callable(render) else str

    cells = tuple(
        ComparisonCell(
            canonical_id=cid,
            value=None if value is None else formatter(value),
            raw=None if value is None else float(value),
            # Extremes are only marked when the row is fully comparable. Highlighting
            # the largest of three known values while a fourth is unknown implies a
            # comparison that was not actually made.
            is_extreme=reason is None and value == best and len({v for _, v in known}) > 1,
        )
        for cid, value in values
    )
    return ComparisonRow(
        field_name=field_name,
        label=label,
        cells=cells,
        direction=direction,
        differs=len({v for _, v in known}) > 1,
        incomparable_reason=reason,
    )


def _text_row(
    field_name: str, label: str, subjects: Sequence[ComparisonSubject], getter: str
) -> ComparisonRow:
    values = [(s.canonical_id, getattr(s, getter)) for s in subjects]
    known = [v for _, v in values if v]
    cells = tuple(
        ComparisonCell(canonical_id=cid, value=str(value) if value else None)
        for cid, value in values
    )
    return ComparisonRow(
        field_name=field_name,
        label=label,
        cells=cells,
        differs=len({str(v) for v in known}) > 1,
        incomparable_reason=None if known else "not recorded for any model in this set",
    )


def _list_row(
    field_name: str, label: str, subjects: Sequence[ComparisonSubject], getter: str
) -> ComparisonRow:
    values = [(s.canonical_id, tuple(getattr(s, getter))) for s in subjects]
    known = [v for _, v in values if v]
    cells = tuple(
        ComparisonCell(canonical_id=cid, value=", ".join(value) if value else None)
        for cid, value in values
    )
    return ComparisonRow(
        field_name=field_name,
        label=label,
        cells=cells,
        differs=len(set(known)) > 1,
        incomparable_reason=None if known else "not derivable for any model in this set",
    )


def _human_parameters(value: float) -> str:
    count = int(value)
    for threshold, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if count >= threshold:
            rendered = f"{count / threshold:.1f}".rstrip("0").rstrip(".")
            return f"{rendered}{suffix}"
    return str(count)


def _human_int(value: float) -> str:
    return f"{int(value):,}"


def compare(subjects: Sequence[ComparisonSubject]) -> Comparison:
    """Build the comparison table. Raises on a set that cannot be compared."""
    if len(subjects) < MIN_SUBJECTS:
        msg = f"a comparison needs at least {MIN_SUBJECTS} models, got {len(subjects)}"
        raise ValueError(msg)
    if len(subjects) > MAX_SUBJECTS:
        msg = f"a comparison holds at most {MAX_SUBJECTS} models, got {len(subjects)}"
        raise ValueError(msg)

    rows = (
        _text_row("provider", "Provider", subjects, "provider"),
        _numeric_row(
            "parameters_total",
            "Parameters",
            subjects,
            "parameters_total",
            Direction.HIGHER,
            _human_parameters,
        ),
        _numeric_row(
            "context_length",
            "Context length",
            subjects,
            "context_length",
            Direction.HIGHER,
            _human_int,
        ),
        _text_row("licence", "Licence", subjects, "licence"),
        _text_row("architecture", "Architecture", subjects, "architecture"),
        _text_row("family", "Family", subjects, "family"),
        _list_row("input_modalities", "Input", subjects, "input_modalities"),
        _list_row("output_modalities", "Output", subjects, "output_modalities"),
        _text_row("release_date", "First seen", subjects, "release_date"),
        _numeric_row("downloads", "Downloads", subjects, "downloads", Direction.HIGHER, _human_int),
        _numeric_row("likes", "Likes", subjects, "likes", Direction.HIGHER, _human_int),
    )

    return Comparison(subjects=tuple(subjects), rows=rows, caveats=_caveats(subjects, rows))


def _caveats(
    subjects: Sequence[ComparisonSubject], rows: Sequence[ComparisonRow]
) -> tuple[str, ...]:
    """State the limits of the comparison next to the comparison itself.

    A caveat in the documentation is a caveat nobody reads.
    """
    caveats = [
        "This compares declared specifications, not measured performance. "
        "No benchmark scores have been ingested."
    ]

    absent = [row.label for row in rows if row.wholly_unknown]
    if absent:
        caveats.append(f"No model in this set declares: {', '.join(absent)}.")

    # Distinguished from the above on purpose. "Nobody declares it" and "some declare
    # it" are different facts, and reporting the second as the first would suggest a
    # field is unavailable when it is merely uneven — which is exactly the sort of
    # detail a reader would use to conclude a model lacks a capability it has.
    partial = [row.label for row in rows if not row.comparable and not row.wholly_unknown]
    if partial:
        caveats.append(
            "Known for only some models, so no extreme is marked: " + ", ".join(partial) + "."
        )

    thin = [s.name for s in subjects if s.completeness < _SPARSE_COMPLETENESS]
    if thin:
        caveats.append(f"Sparse metadata for: {', '.join(thin)}.")

    return tuple(caveats)
