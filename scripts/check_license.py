#!/usr/bin/env python
"""Verify that LICENSE is present and that pyproject agrees with it."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_SPDX = "MIT"
EXPECTED_TITLE = "MIT License"


def main() -> int:
    license_file = REPO_ROOT / "LICENSE"
    pyproject = REPO_ROOT / "pyproject.toml"

    if not license_file.exists():
        sys.stderr.write("FAIL: LICENSE is missing\n")
        return 1

    text = license_file.read_text(encoding="utf-8")
    if EXPECTED_TITLE not in text:
        sys.stderr.write(f"FAIL: LICENSE is not the {EXPECTED_TITLE}\n")
        return 1

    if "Copyright" not in text:
        sys.stderr.write("FAIL: LICENSE has no copyright line.\n")
        return 1

    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    declared = data.get("project", {}).get("license")
    if declared != EXPECTED_SPDX:
        sys.stderr.write(
            f"FAIL: pyproject declares license={declared!r}, "
            f"but LICENSE is {EXPECTED_SPDX}. They must agree.\n"
        )
        return 1

    sys.stdout.write(f"OK: {EXPECTED_SPDX}, LICENSE and pyproject agree.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
