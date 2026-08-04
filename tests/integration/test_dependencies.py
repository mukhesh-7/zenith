"""Integration tests against real Postgres, Redis, and MinIO.

Never SQLite, never fakeredis, never moto: JSONB, locking, consumer-group semantics
and S3 signing are exactly what a substitute gets subtly wrong, and a green test
against a substitute is worse than no test because it is believed.

Requires a Docker daemon; skipped automatically otherwise.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.minio import MinioContainer
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

from zenith.platform.cache.redis_client import RedisProbe, close_redis
from zenith.platform.db.engine import create_engine, dispose_engine, session_scope
from zenith.platform.db.health import DatabaseProbe
from zenith.platform.locks.redis_lease import RedisLease
from zenith.platform.storage.object_store import (
    ObjectStoreProbe,
    create_object_store,
    ensure_buckets,
)
from zenith.shared.config.sections.database import DatabaseSettings
from zenith.shared.config.sections.storage import StorageSettings
from zenith.shared.kernel.health import HealthStatus
from zenith.shared.kernel.leases import LeaseLostError

pytestmark = pytest.mark.integration


# ── Containers, one per session ──────────────────────────────────────────────


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    with PostgresContainer("postgres:16.6-alpine", driver="asyncpg") as container:
        yield container


@pytest.fixture(scope="session")
def redis_container() -> Iterator[RedisContainer]:
    with RedisContainer("redis:7.4-alpine") as container:
        yield container


@pytest.fixture(scope="session")
def minio_container() -> Iterator[MinioContainer]:
    with MinioContainer("minio/minio:RELEASE.2024-12-18T13-15-44Z") as container:
        yield container


@pytest.fixture
async def engine(postgres_container: PostgresContainer) -> AsyncIterator[AsyncEngine]:
    settings = DatabaseSettings(dsn=postgres_container.get_connection_url(), pool_size=2)
    engine = create_engine(settings)
    yield engine
    await dispose_engine(engine)


@pytest.fixture
async def redis_client(redis_container: RedisContainer) -> AsyncIterator[Redis]:
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    client: Redis = Redis.from_url(f"redis://{host}:{port}/0", decode_responses=False)
    await client.flushall()
    yield client
    await close_redis(client)


@pytest.fixture
def storage_settings(minio_container: MinioContainer) -> StorageSettings:
    config = minio_container.get_config()
    return StorageSettings(
        endpoint=f"http://{config['endpoint']}",
        access_key=config["access_key"],
        secret_key=config["secret_key"],
        bucket_captures="test-captures",
        bucket_assets="test-assets",
        use_tls=False,
    )


# ── Postgres ─────────────────────────────────────────────────────────────────


class TestDatabase:
    async def test_the_probe_reports_a_live_database(self, engine: AsyncEngine) -> None:
        result = await DatabaseProbe(engine).check()
        assert result.status is HealthStatus.OK
        assert result.latency_ms is not None

    async def test_the_probe_reports_a_dead_database_without_raising(self) -> None:
        """A probe that raises turns readiness into a 500 and hides every other
        dependency's status."""
        dead = create_engine(
            DatabaseSettings(
                dsn="postgresql+asyncpg://nobody:nobody@127.0.0.1:1/nothing",
                pool_timeout_s=1,
            )
        )
        try:
            result = await DatabaseProbe(dead).check()
        finally:
            await dispose_engine(dead)

        assert result.status is HealthStatus.FAILED

    async def test_probe_detail_never_leaks_a_credential(self) -> None:
        """Driver errors routinely embed the whole connection string, and this detail
        is served over HTTP."""
        dead = create_engine(
            DatabaseSettings(
                dsn="postgresql+asyncpg://leaked_user:hunter2@127.0.0.1:1/nothing",
                pool_timeout_s=1,
            )
        )
        try:
            result = await DatabaseProbe(dead).check()
        finally:
            await dispose_engine(dead)

        assert result.detail is not None
        assert "hunter2" not in result.detail
        assert "leaked_user" not in result.detail

    async def test_a_session_rolls_back_on_failure(self, engine: AsyncEngine) -> None:
        from sqlalchemy import text

        factory_engine = engine
        from zenith.platform.db.engine import create_session_factory

        factory = create_session_factory(factory_engine)

        async with session_scope(factory) as session:
            await session.execute(text("CREATE TABLE IF NOT EXISTS rollback_probe (id int)"))

        with pytest.raises(RuntimeError):
            async with session_scope(factory) as session:
                await session.execute(text("INSERT INTO rollback_probe VALUES (1)"))
                msg = "deliberate"
                raise RuntimeError(msg)

        async with session_scope(factory) as session:
            count = await session.execute(text("SELECT count(*) FROM rollback_probe"))
            assert count.scalar_one() == 0


# ── Redis ────────────────────────────────────────────────────────────────────


class TestRedis:
    async def test_the_probe_reports_a_live_cache(self, redis_client: Redis) -> None:
        assert (await RedisProbe(redis_client).check()).status is HealthStatus.OK


class TestLease:
    """The scheduler singleton, against a real Redis.

    The Lua compare-and-set semantics are the whole mechanism, and they are exactly
    what an in-memory fake cannot verify.
    """

    async def test_one_holder_at_a_time(self, redis_client: Redis) -> None:
        first = RedisLease(redis_client, "test:lease:a", ttl_s=10)
        second = RedisLease(redis_client, "test:lease:a", ttl_s=10)

        assert await first.acquire() is True
        assert await second.acquire() is False

    async def test_release_lets_the_next_holder_in(self, redis_client: Redis) -> None:
        first = RedisLease(redis_client, "test:lease:b", ttl_s=10)
        second = RedisLease(redis_client, "test:lease:b", ttl_s=10)

        await first.acquire()
        await first.release()

        assert await second.acquire() is True

    async def test_a_stale_holder_cannot_release_its_successor(self, redis_client: Redis) -> None:
        """The reason release is a compare-and-delete rather than a DEL.

        A plain DEL would let a process whose lease already expired delete the lease
        its successor now holds — and then both would be running.
        """
        stale = RedisLease(redis_client, "test:lease:c", ttl_s=10, owner="stale-owner")
        await stale.acquire()

        # The lease expires and someone else takes it.
        await redis_client.delete("test:lease:c")
        successor = RedisLease(redis_client, "test:lease:c", ttl_s=10, owner="successor-owner")
        assert await successor.acquire() is True

        # The stale holder still believes it is the leader and shuts down.
        await stale.release()

        assert await redis_client.get("test:lease:c") == b"successor-owner"
        assert successor.held

    async def test_renewal_fails_once_the_lease_is_gone(self, redis_client: Redis) -> None:
        lease = RedisLease(redis_client, "test:lease:d", ttl_s=10)
        await lease.acquire()

        await redis_client.delete("test:lease:d")

        with pytest.raises(LeaseLostError):
            await lease.renew()
        assert not lease.held

    async def test_renewal_extends_the_ttl(self, redis_client: Redis) -> None:
        lease = RedisLease(redis_client, "test:lease:e", ttl_s=10)
        await lease.acquire()

        await redis_client.pexpire("test:lease:e", 500)
        await lease.renew()

        assert await redis_client.pttl("test:lease:e") > 5000


# ── Object storage ───────────────────────────────────────────────────────────


class TestObjectStorage:
    async def test_buckets_are_created_idempotently(
        self, storage_settings: StorageSettings
    ) -> None:
        client = create_object_store(storage_settings)

        await ensure_buckets(client, storage_settings.buckets)
        await ensure_buckets(client, storage_settings.buckets)  # again: must not fail

        existing = {b["Name"] for b in client.list_buckets()["Buckets"]}
        assert set(storage_settings.buckets) <= existing

    async def test_the_probe_reports_reachable_buckets(
        self, storage_settings: StorageSettings
    ) -> None:
        client = create_object_store(storage_settings)
        await ensure_buckets(client, storage_settings.buckets)

        result = await ObjectStoreProbe(client, storage_settings.buckets).check()
        assert result.status is HealthStatus.OK

    async def test_the_probe_fails_on_a_missing_bucket(
        self, storage_settings: StorageSettings
    ) -> None:
        client = create_object_store(storage_settings)
        result = await ObjectStoreProbe(client, ("bucket-that-does-not-exist",)).check()
        assert result.status is HealthStatus.FAILED


# ── Migrations ───────────────────────────────────────────────────────────────


class TestMigrations:
    """The a later release gate: migrations apply.

    Alembic's online mode calls `asyncio.run()` itself, so `command.upgrade` cannot be
    invoked from inside a running loop — it is run in a worker thread here. That is not
    a workaround for a defect: the migrator is a run-to-completion process with a
    synchronous entrypoint, and owning its own event loop is the correct shape for it.
    """

    async def test_the_baseline_applies_to_an_empty_database(
        self,
        postgres_container: PostgresContainer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Applying it creates `alembic_version`, which readiness compares against."""
        import asyncio

        from alembic import command
        from sqlalchemy import text

        from zenith.bootstrap.roles.migrate import alembic_config
        from zenith.shared.config.settings import Settings

        dsn = postgres_container.get_connection_url()
        monkeypatch.setenv("ZENITH_DB_DSN", dsn)
        settings = Settings()
        assert settings.database.dsn == dsn

        await asyncio.to_thread(command.upgrade, alembic_config(settings), "head")

        engine = create_engine(DatabaseSettings(dsn=dsn))
        try:
            async with engine.connect() as connection:
                result = await connection.execute(text("SELECT version_num FROM alembic_version"))
                assert result.scalar_one() == "0001_initial"
        finally:
            await dispose_engine(engine)

    async def test_the_probe_agrees_the_schema_is_at_head(
        self,
        postgres_container: PostgresContainer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A revision check that never passes is worse than none: every replica stays
        out of the load balancer and the deploy looks like a dependency outage."""
        import asyncio

        from alembic import command

        from zenith.bootstrap.container import REPO_ROOT
        from zenith.bootstrap.roles.migrate import alembic_config
        from zenith.platform.db.health import MigrationProbe
        from zenith.shared.config.settings import Settings

        dsn = postgres_container.get_connection_url()
        monkeypatch.setenv("ZENITH_DB_DSN", dsn)
        await asyncio.to_thread(command.upgrade, alembic_config(Settings()), "head")

        engine = create_engine(DatabaseSettings(dsn=dsn))
        try:
            probe = MigrationProbe(engine, alembic_ini=REPO_ROOT / "alembic.ini")
            assert probe.expected_heads() == ("0001_initial",)
            assert (await probe.check()).status is HealthStatus.OK
        finally:
            await dispose_engine(engine)
