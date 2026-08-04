"""The object graph.

Each role builds only what it uses, so startup is fast and a role cannot fail on a
dependency it never touches.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from zenith.bootstrap.lifecycle import Lifecycle
from zenith.bootstrap.roles import Role
from zenith.platform.cache.redis_client import RedisProbe, close_redis, create_redis
from zenith.platform.db.engine import create_engine, create_session_factory, dispose_engine
from zenith.platform.db.health import DatabaseProbe, MigrationProbe
from zenith.platform.locks.redis_lease import RedisLease
from zenith.platform.storage.object_store import ObjectStoreProbe, create_object_store
from zenith.shared.config.settings import Settings
from zenith.shared.kernel.clock import Clock, SystemClock
from zenith.shared.kernel.health import HealthProbe
from zenith.shared.kernel.leases import Lease
from zenith.shared.observability.logging import get_logger

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

_log = get_logger(__name__)

SCHEDULER_LEASE_KEY = "zenith:lease:scheduler"

# Locates alembic.ini for the migration revision probe. The image runs from source
# rather than installing the package, which keeps this path stable.
REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    role: Role
    clock: Clock
    lifecycle: Lifecycle
    engine: AsyncEngine | None = None
    session_factory: async_sessionmaker[AsyncSession] | None = None
    redis: Redis | None = None
    object_store: S3Client | None = None
    scheduler_lease: Lease | None = None
    probes: tuple[HealthProbe, ...] = field(default_factory=tuple)

    def require_engine(self) -> AsyncEngine:
        if self.engine is None:
            msg = f"role {self.role.value} was not wired with a database engine"
            raise RuntimeError(msg)
        return self.engine

    def require_redis(self) -> Redis:
        if self.redis is None:
            msg = f"role {self.role.value} was not wired with a Redis client"
            raise RuntimeError(msg)
        return self.redis

    def require_lease(self) -> Lease:
        if self.scheduler_lease is None:
            msg = f"role {self.role.value} was not wired with a scheduler lease"
            raise RuntimeError(msg)
        return self.scheduler_lease


def build_container(settings: Settings, role: Role) -> Container:
    lifecycle = Lifecycle(grace_s=settings.worker.shutdown_grace_s)
    clock: Clock = SystemClock()
    probes: list[HealthProbe] = []

    engine = create_engine(settings.database)
    session_factory = create_session_factory(engine)
    lifecycle.on_shutdown("database", lambda: dispose_engine(engine))
    probes.append(DatabaseProbe(engine))

    # The migrator's whole job is that this check does not pass yet.
    if role is not Role.MIGRATE:
        probes.append(MigrationProbe(engine, alembic_ini=REPO_ROOT / "alembic.ini"))

    redis: Redis | None = None
    if role is not Role.MIGRATE:
        redis = create_redis(settings.redis)
        client = redis
        lifecycle.on_shutdown("redis", lambda: close_redis(client))
        probes.append(RedisProbe(redis))

    scheduler_lease: Lease | None = None
    if role.needs_lease and redis is not None:
        scheduler_lease = RedisLease(
            redis,
            SCHEDULER_LEASE_KEY,
            ttl_s=float(settings.worker.scheduler_lease_ttl_s),
        )

    object_store: S3Client | None = None
    if role in (Role.SERVE, Role.API, Role.WORKER, Role.MIGRATE, Role.ADMIN):
        object_store = create_object_store(settings.storage)
        probes.append(ObjectStoreProbe(object_store, settings.storage.buckets))

    _log.debug("container.built", role=role.value, probes=[probe.name for probe in probes])

    return Container(
        settings=settings,
        role=role,
        clock=clock,
        lifecycle=lifecycle,
        engine=engine,
        session_factory=session_factory,
        redis=redis,
        object_store=object_store,
        scheduler_lease=scheduler_lease,
        probes=tuple(probes),
    )
