#!/usr/bin/env python
"""Verify that .env.example documents every setting the code reads.

A setting the code reads but the file omits fails the build. A documented variable
nothing reads only warns: the file reserves names below its marker.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from zenith.shared.config.settings import Settings  # noqa: E402

FUTURE_MARKER = "Reserved. Not read yet"


def documented_variables(env_example: Path) -> tuple[set[str], set[str]]:
    """Split the file into active and reserved variable names."""
    active: set[str] = set()
    future: set[str] = set()
    seen_marker = False

    pattern = re.compile(r"^#?\s*(ZENITH_[A-Z0-9_]+)\s*=")
    for line in env_example.read_text(encoding="utf-8").splitlines():
        if FUTURE_MARKER in line:
            seen_marker = True
        match = pattern.match(line.strip())
        if not match:
            continue
        (future if seen_marker else active).add(match.group(1))
    return active, future


def required_variables() -> dict[str, bool]:
    """Every ZENITH_* variable the settings model reads, mapped to whether required."""
    prefixes = {
        "runtime": "ZENITH_",
        "database": "ZENITH_DB_",
        "discovery": "ZENITH_DISCOVERY_",
        "delivery": "ZENITH_NOTIFY_",
        "redis": "ZENITH_REDIS_",
        "storage": "ZENITH_S3_",
        "api": "ZENITH_API_",
        "security": "ZENITH_",
        "observability": "ZENITH_",
        "worker": "ZENITH_",
    }
    variables: dict[str, bool] = {}
    for section_name, field in Settings.model_fields.items():
        prefix = prefixes.get(section_name)
        section_type = field.annotation
        if prefix is None or section_type is None or not hasattr(section_type, "model_fields"):
            continue
        for field_name, section_field in section_type.model_fields.items():
            variables[f"{prefix}{field_name.upper()}"] = section_field.is_required()
    return variables


def main() -> int:
    env_example = REPO_ROOT / ".env.example"
    if not env_example.exists():
        sys.stderr.write("FAIL: .env.example is missing\n")
        return 1

    active, future = documented_variables(env_example)
    documented = active | future
    expected = required_variables()

    undocumented = sorted(name for name in expected if name not in documented)
    stale = sorted(name for name in active if name not in expected)

    if undocumented:
        sys.stderr.write("FAIL: settings the code reads but .env.example does not document:\n")
        for name in undocumented:
            marker = "required" if expected[name] else "optional"
            sys.stderr.write(f"  · {name}  ({marker})\n")
        sys.stderr.write("\nEvery variable needs a type, a default, and whether it is required.\n")
        return 1

    if stale:
        sys.stdout.write("WARN: documented above the reserved marker but never read:\n")
        for name in stale:
            sys.stdout.write(f"  · {name}\n")

    required_count = sum(1 for is_required in expected.values() if is_required)
    sys.stdout.write(
        f"OK: {len(expected)} settings documented "
        f"({required_count} required, {len(future)} reserved).\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
