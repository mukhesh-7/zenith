"""Terminal rendering for the operator CLI.

Colour is applied only when the stream is a TTY. `make diagnose > report.txt` and a CI
job's log are both read later by someone who did not run the command, and escape
sequences in that file are noise at best and a mangled grep at worst.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Sequence
from typing import Final, TextIO

from zenith.shared.kernel.health import HealthStatus

RESET: Final = "\033[0m"
_CODES: Final[dict[str, str]] = {
    "bold": "\033[1m",
    "dim": "\033[2m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "red": "\033[31m",
    "cyan": "\033[36m",
}

_STATUS_COLOUR: Final[dict[HealthStatus, str]] = {
    HealthStatus.OK: "green",
    HealthStatus.DEGRADED: "yellow",
    HealthStatus.FAILED: "red",
}

# Padded to a fixed width so the columns after them line up regardless of status.
_STATUS_LABEL: Final[dict[HealthStatus, str]] = {
    HealthStatus.OK: "ok  ",
    HealthStatus.DEGRADED: "warn",
    HealthStatus.FAILED: "FAIL",
}

CLEAR_SCREEN: Final = "\033[2J\033[H"


class Writer:
    """A stream plus the one fact worth knowing about it: whether a human is watching.

    Passed rather than reached for, so a test captures output by handing over a
    `StringIO` instead of monkeypatching `sys.stdout`.
    """

    def __init__(self, stream: TextIO | None = None, *, colour: bool | None = None) -> None:
        self._stream = stream if stream is not None else sys.stdout
        if colour is None:
            # `isatty` is missing on some substituted streams, not just False.
            colour = bool(getattr(self._stream, "isatty", lambda: False)())
        self._colour = colour

    @property
    def is_tty(self) -> bool:
        return self._colour

    def paint(self, text: str, *styles: str) -> str:
        if not self._colour or not styles:
            return text
        prefix = "".join(_CODES[style] for style in styles if style in _CODES)
        return f"{prefix}{text}{RESET}" if prefix else text

    def line(self, text: str = "", *styles: str) -> None:
        self._stream.write(self.paint(text, *styles) + "\n")

    def raw(self, text: str) -> None:
        self._stream.write(text)

    def heading(self, text: str) -> None:
        self.line(text, "bold")
        self.line("─" * len(text), "dim")

    def field(self, label: str, value: str, *, width: int = 30) -> None:
        self.line(f"  {label:<{width}} {value}")

    def status(self, status: HealthStatus) -> str:
        return self.paint(_STATUS_LABEL[status], _STATUS_COLOUR[status], "bold")

    def table(self, headers: Sequence[str], rows: Iterable[Sequence[str]]) -> None:
        """Column widths from the content, so a long dependency name never wraps."""
        materialised = [tuple(row) for row in rows]
        widths = [len(header) for header in headers]
        for row in materialised:
            for index, cell in enumerate(row):
                widths[index] = max(widths[index], _visible_length(cell))

        last = len(headers) - 1
        header = "  ".join(h if i == last else h.ljust(widths[i]) for i, h in enumerate(headers))
        self.line("  " + header.rstrip(), "dim")

        for row in materialised:
            # The final column is not padded: trailing whitespace on every line makes
            # the output annoying to copy and noisy to diff.
            padded = [
                cell if index == last else cell + " " * (widths[index] - _visible_length(cell))
                for index, cell in enumerate(row)
            ]
            self.line(("  " + "  ".join(padded)).rstrip())

    def flush(self) -> None:
        self._stream.flush()


def _visible_length(text: str) -> int:
    """Length as rendered, ignoring escape sequences.

    Without this, a coloured cell counts its own escape codes toward the column width
    and every row after it is short by nine characters.
    """
    length = 0
    in_escape = False
    for char in text:
        if in_escape:
            in_escape = char != "m"
        elif char == "\033":
            in_escape = True
        else:
            length += 1
    return length


_SECONDS_PER_MINUTE: Final = 60
_MINUTES_PER_HOUR: Final = 60
_HOURS_PER_DAY: Final = 24


def duration(seconds: float | None) -> str:
    """Human-scaled uptime: an operator reads `3h 12m`, not `11520.4`."""
    if seconds is None:
        return "-"
    total = int(seconds)
    if total < _SECONDS_PER_MINUTE:
        return f"{seconds:.1f}s"
    minutes, secs = divmod(total, _SECONDS_PER_MINUTE)
    if minutes < _MINUTES_PER_HOUR:
        return f"{minutes}m {secs}s"
    hours, minutes = divmod(minutes, _MINUTES_PER_HOUR)
    if hours < _HOURS_PER_DAY:
        return f"{hours}h {minutes}m"
    days, hours = divmod(hours, _HOURS_PER_DAY)
    return f"{days}d {hours}h"


def latency(milliseconds: float | None) -> str:
    return "-" if milliseconds is None else f"{milliseconds:.1f}ms"
