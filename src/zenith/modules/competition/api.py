"""The competition module's public surface."""

from __future__ import annotations

from collections.abc import Sequence

from zenith.modules.competition.domain.comparison import (
    MAX_SUBJECTS,
    MIN_SUBJECTS,
    Comparison,
    ComparisonCell,
    ComparisonRow,
    ComparisonSubject,
    Direction,
    compare,
)

__all__ = [
    "MAX_SUBJECTS",
    "MIN_SUBJECTS",
    "Comparison",
    "ComparisonCell",
    "ComparisonRow",
    "ComparisonSubject",
    "CompetitionService",
    "Direction",
]


class CompetitionService:
    """ "How do these compare?" — the module, as one object.

    Stateless: it holds no repository because it owns no data. The caller supplies the
    subjects, which keeps competition independent of the catalog (R4) and makes the
    whole module unit-testable with no infrastructure at all.
    """

    def compare(self, subjects: Sequence[ComparisonSubject]) -> Comparison:
        return compare(subjects)
