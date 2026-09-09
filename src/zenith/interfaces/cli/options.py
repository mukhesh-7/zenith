"""A three-option argument parser.

Deliberately not `argparse`. These commands take two numeric options between them, and
argparse's failure mode is to call `sys.exit` — which inside the interactive console
would end the whole session on a typo instead of printing a line and re-prompting.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Options:
    values: dict[str, float]
    positional: list[str] = field(default_factory=list)
    error: str | None = None

    def number(self, name: str, *, minimum: float | None = None) -> float:
        value = self.values[name]
        return value if minimum is None else max(value, minimum)


def parse(arguments: list[str], defaults: dict[str, float]) -> Options:
    """Pull `--name value` and `--name=value` out of an argument list.

    Anything left over is positional, and every command here treats leftovers as a
    usage error rather than ignoring them: a silently dropped argument is how an
    operator ends up believing a flag took effect.
    """
    values = dict(defaults)
    positional: list[str] = []
    index = 0

    while index < len(arguments):
        argument = arguments[index]
        if not argument.startswith("--"):
            positional.append(argument)
            index += 1
            continue

        key, _, inline = argument[2:].partition("=")
        key = key.replace("-", "_")
        if key not in values:
            return Options(values, positional, f"unknown option: --{key}")

        if inline:
            raw = inline
            index += 1
        elif index + 1 < len(arguments):
            raw = arguments[index + 1]
            index += 2
        else:
            return Options(values, positional, f"--{key} needs a value")

        try:
            values[key] = float(raw)
        except ValueError:
            return Options(values, positional, f"--{key} expects a number, got {raw!r}")

    return Options(values, positional, None)
