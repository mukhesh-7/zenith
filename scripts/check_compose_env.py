#!/usr/bin/env python
"""Verify the Compose stack passes every setting the code reads.

`docker-compose.yml` hands each container an **explicit list** of environment
variables. That list is the only way a setting reaches a container: anything absent from
it is silently ignored, however carefully it was set in `.env`.

Silently is the problem. There is no error, no warning, and no failed start — the
service simply runs on the default and the operator concludes the feature is broken.
That is exactly what happened when the discovery and notification settings were added:
`.env` held a real Telegram token, `check_env.py` passed because `.env.example`
documented it, and the container saw an empty string.

`check_env.py` proves a setting is *documented*. This proves it is *delivered*.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from zenith.shared.config.settings import _SECTIONS  # noqa: E402

COMPOSE = REPO_ROOT / "docker" / "docker-compose.yml"


def settings_the_code_reads() -> dict[str, bool]:
    """Every `ZENITH_*` variable, mapped to whether it is required."""
    variables: dict[str, bool] = {}
    for section_type, prefix in _SECTIONS.values():
        for field_name, field in section_type.model_fields.items():
            variables[f"{prefix}{field_name.upper()}"] = field.is_required()
    return variables


def variables_compose_passes(compose: Path) -> set[str]:
    """Names on the left of a `KEY: ${...}` mapping in the file."""
    return set(re.findall(r"^\s+(ZENITH_[A-Z0-9_]+):", compose.read_text(), re.M))


def main() -> int:
    if not COMPOSE.exists():
        sys.stderr.write(f"FAIL: {COMPOSE} is missing\n")
        return 1

    expected = settings_the_code_reads()
    passed = variables_compose_passes(COMPOSE)
    missing = sorted(name for name in expected if name not in passed)

    if missing:
        sys.stderr.write(
            "FAIL: settings the code reads but the Compose stack never passes to a container:\n"
        )
        for name in missing:
            marker = "required" if expected[name] else "optional"
            sys.stderr.write(f"  · {name}  ({marker})\n")
        sys.stderr.write(
            "\nA setting absent from docker-compose.yml's environment list is ignored\n"
            "silently: the container runs on the default and nothing reports it.\n"
            "Add each one to the `x-app-env` anchor.\n"
        )
        return 1

    stale = sorted(name for name in passed if name not in expected)
    if stale:
        sys.stdout.write("WARN: passed to containers but no longer read by the code:\n")
        for name in stale:
            sys.stdout.write(f"  · {name}\n")

    sys.stdout.write(f"OK: all {len(expected)} settings reach the containers.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
