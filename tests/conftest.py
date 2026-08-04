"""Shared test fixtures.

Determinism is mandatory (10-testing §1): injected clock, no network, no wall-clock
reads, no shared state between tests. A flaky test is treated as a defect, not noise.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.fakes.clock import FrozenClock
from tests.fakes.probes import FakeProbe
from zenith.bootstrap.container import Container
from zenith.bootstrap.lifecycle import Lifecycle
from zenith.bootstrap.roles import Role
from zenith.shared.config.settings import Settings
from zenith.shared.kernel.health import HealthProbe
from zenith.shared.observability.logging import configure_logging

# A complete, valid local configuration. Individual tests override single keys rather
# than assembling their own, so a new required setting breaks one place, not thirty.
BASE_ENV: dict[str, str] = {
    "ZENITH_ENV": "local",
    "ZENITH_LOG_LEVEL": "debug",
    "ZENITH_LOG_FORMAT": "json",
    "ZENITH_DEBUG": "false",
    "ZENITH_DB_DSN": "postgresql+asyncpg://zenith:zenith@localhost:5432/zenith_test",
    "ZENITH_REDIS_URL": "redis://localhost:6379/1",
    "ZENITH_S3_ENDPOINT": "http://localhost:9000",
    "ZENITH_S3_ACCESS_KEY": "test-access",
    "ZENITH_S3_SECRET_KEY": "test-secret",
    "ZENITH_API_KEY_HASH_SECRET": "local-development-only-not-a-secret",
}


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Give every test the same clean environment.

    Autouse and unconditional, because there are two ways the developer's machine can
    leak into a settings test and both have to be closed:

    1. **Shell variables.** Any `ZENITH_*` already exported is removed, then the known
       baseline is set.
    2. **A `.env` file in the working directory.** The settings sections declare
       `env_file=".env"`, which pydantic-settings resolves relative to the *current*
       directory — so running the suite from a repository root that has a `.env` (which
       it does, the moment anyone runs `make up`) silently supplies the very values a
       test is trying to prove are missing. Changing directory is what closes it.

    This was not hypothetical: creating `.env` for a local bring-up turned six passing
    tests red, which is the correct behaviour of a suite that should never have depended
    on an untracked file in the first place.

    Everything the tests reach for on disk — `alembic.ini`, `migrations/` — is addressed
    through the absolute `REPO_ROOT`, so the working directory is free to move.
    """
    for key in list(os.environ):
        if key.startswith("ZENITH_"):
            monkeypatch.delenv(key, raising=False)
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def _quiet_logging() -> None:
    """Configure logging once per test so log calls neither crash nor spam."""
    configure_logging(level="error", json_output=True, service_name="test")


@pytest.fixture
def settings() -> Settings:
    """A valid local settings object."""
    return Settings()


@pytest.fixture
def make_settings(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Build settings with overrides: `make_settings(ZENITH_ENV="production")`."""

    def factory(**overrides: str) -> Settings:
        for key, value in overrides.items():
            monkeypatch.setenv(key, value)
        return Settings()

    return factory


@pytest.fixture
def frozen_clock() -> FrozenClock:
    """A clock pinned to a fixed instant."""
    return FrozenClock(datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC))


@pytest.fixture
def lifecycle() -> Lifecycle:
    return Lifecycle(grace_s=1.0)


@pytest.fixture
def make_container(settings: Settings, frozen_clock: FrozenClock) -> Any:
    """Build a container with fake probes and no real infrastructure.

    The point of the architecture is that this is possible: the HTTP surface can be
    tested against substituted ports without a database, a broker, or a container
    runtime anywhere in sight.
    """

    def factory(
        *probes: HealthProbe,
        role: Role = Role.API,
        lifecycle: Lifecycle | None = None,
        started: bool = True,
    ) -> Container:
        life = lifecycle or Lifecycle(grace_s=1.0)
        if started:
            life.mark_started()
        return Container(
            settings=settings,
            role=role,
            clock=frozen_clock,
            lifecycle=life,
            probes=probes or (FakeProbe("postgres"), FakeProbe("redis")),
        )

    return factory


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> Iterator[None] | None:
    """Skip integration tests when there is no Docker daemon to run containers on."""
    if config.getoption("-m") == "integration":
        return None

    import shutil

    if shutil.which("docker"):
        return None

    skip = pytest.mark.skip(reason="no Docker daemon; run `make test-integration` where one exists")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)
    return None
