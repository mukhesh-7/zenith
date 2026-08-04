"""`zenith admin diagnose` — configuration and dependency status.

Answers "which of the four things is broken" faster than reading four sets of logs.
Plain text to stdout: a human is reading it at a terminal.
"""

from __future__ import annotations

import sys

from zenith.bootstrap.container import Container
from zenith.shared.kernel.health import HealthStatus, check_all

_SYMBOL = {
    HealthStatus.OK: "ok  ",
    HealthStatus.DEGRADED: "warn",
    HealthStatus.FAILED: "FAIL",
}


async def diagnose(container: Container) -> int:
    out = sys.stdout
    out.write("Zenith diagnostics\n")
    out.write("=" * 60 + "\n\n")

    out.write("Configuration (redacted)\n")
    for key, value in container.settings.describe().items():
        out.write(f"  {key:<28} {value}\n")

    out.write("\nDependencies\n")
    report = await check_all(container.probes)
    for dep in report.dependencies:
        latency = f"{dep.latency_ms:.1f}ms" if dep.latency_ms is not None else "-"
        out.write(f"  [{_SYMBOL[dep.status]}] {dep.name:<20} {latency:>10}")
        if dep.detail:
            out.write(f"  — {dep.detail}")
        out.write("\n")

    out.write(f"\nOverall: {report.status.value}\n")
    return 0 if report.is_ready else 1
