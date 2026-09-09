"""The object graph.

Each role builds only what it uses, so startup is fast and a role cannot fail on a
dependency it never touches.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from zenith.bootstrap.lifecycle import Lifecycle
from zenith.bootstrap.roles import Role
from zenith.modules.catalog.api import CatalogService
from zenith.modules.catalog.application.register import RegisterModel
from zenith.modules.catalog.infrastructure.unit_of_work import catalog_unit_of_work
from zenith.modules.competition.api import CompetitionService
from zenith.modules.delivery.api import DeliveryService, NotificationRule
from zenith.modules.delivery.application.notify import NotifyReleases
from zenith.modules.delivery.application.ports import MessageSender
from zenith.modules.delivery.infrastructure.repositories import SqlNotificationRepository
from zenith.modules.delivery.infrastructure.senders import (
    DISCORD_DOMAIN,
    TELEGRAM_DOMAIN,
    DiscordSender,
    GenericWebhookSender,
    TelegramSender,
)
from zenith.modules.discovery.api import DiscoveryService
from zenith.modules.discovery.application.poll import PollSource
from zenith.modules.discovery.application.ports import SourceConnector
from zenith.modules.discovery.infrastructure.huggingface import (
    HUGGINGFACE_MODELS,
    HuggingFaceModelsConnector,
)
from zenith.modules.discovery.infrastructure.repositories import SqlConnectorStatusRepository
from zenith.modules.discovery.infrastructure.unit_of_work import discovery_unit_of_work
from zenith.platform.cache.redis_client import RedisProbe, close_redis, create_redis
from zenith.platform.db.engine import create_engine, create_session_factory, dispose_engine
from zenith.platform.db.health import DatabaseProbe, MigrationProbe
from zenith.platform.http.fetcher import Fetcher, build_fetcher
from zenith.platform.locks.redis_lease import RedisLease
from zenith.platform.storage.capture import ObjectStoreCaptureStore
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
    fetcher: Fetcher | None = None
    discovery: DiscoveryService | None = None
    catalog: CatalogService | None = None
    competition: CompetitionService | None = None
    delivery: DeliveryService | None = None
    probes: tuple[HealthProbe, ...] = field(default_factory=tuple)

    def require_discovery(self) -> DiscoveryService:
        if self.discovery is None:
            msg = (
                f"role {self.role.value} was not wired with discovery; "
                "set ZENITH_DISCOVERY_ENABLED=true"
            )
            raise RuntimeError(msg)
        return self.discovery

    def require_delivery(self) -> DeliveryService:
        if self.delivery is None:
            msg = f"role {self.role.value} was not wired with delivery"
            raise RuntimeError(msg)
        return self.delivery

    def require_competition(self) -> CompetitionService:
        if self.competition is None:
            msg = f"role {self.role.value} was not wired with competition"
            raise RuntimeError(msg)
        return self.competition

    def require_catalog(self) -> CatalogService:
        if self.catalog is None:
            msg = f"role {self.role.value} was not wired with the catalog"
            raise RuntimeError(msg)
        return self.catalog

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


@dataclass(frozen=True, slots=True)
class Pipeline:
    """What the product modules need, or nothing when the role does not serve them."""

    fetcher: Fetcher | None = None
    discovery: DiscoveryService | None = None
    catalog: CatalogService | None = None
    competition: CompetitionService | None = None
    delivery: DeliveryService | None = None


def _build_pipeline(
    settings: Settings,
    role: Role,
    *,
    clock: Clock,
    lifecycle: Lifecycle,
    session_factory: async_sessionmaker[AsyncSession],
    object_store: S3Client | None,
) -> Pipeline:
    """Construct the product modules.

    Split out of `build_container` because the composition root is the one place allowed
    to know every concrete class, and that makes it the one place that grows every time
    a module is added. Splitting it keeps each half readable; it does not move the
    authority anywhere else — this is still bootstrap, and still the only place adapters
    are built (R7).
    """
    # ── The walking skeleton (ADR-0023) ──────────────────────────────────────
    # This is the only place a connector, a fetcher or a repository is constructed.
    # A driving adapter that wanted one would be reaching past the composition root,
    # which is what R5 and R7 exist to prevent.
    fetcher: Fetcher | None = None
    discovery: DiscoveryService | None = None
    catalog: CatalogService | None = None
    competition: CompetitionService | None = None
    delivery: DeliveryService | None = None

    wants_pipeline = role in (Role.SERVE, Role.API, Role.WORKER, Role.SCHEDULER, Role.ADMIN)
    if wants_pipeline and settings.discovery.enabled and object_store is not None:
        connectors: list[SourceConnector] = []
        capture_store = ObjectStoreCaptureStore(object_store, settings.storage.bucket_captures)

        # The allowlist is assembled from what the connectors declare, plus whatever an
        # operator added by hand. A connector therefore cannot reach a host it never
        # declared — the descriptor is the single source of that string, so the two can
        # never drift apart the way a hardcoded copy would.
        enabled_sources = (HUGGINGFACE_MODELS,)
        allowlist = (
            frozenset(source.egress_domain for source in enabled_sources if source.enabled)
            | settings.security.egress_allowlist
        )

        # Notification endpoints are outbound calls too, so their hosts join the same
        # allowlist rather than getting a second, unpoliced way out of the process. A
        # generic webhook contributes its own host, which is the operator explicitly
        # authorising that destination by configuring it.
        if settings.delivery.enabled:
            if settings.delivery.telegram_configured:
                allowlist |= {TELEGRAM_DOMAIN}
            if settings.delivery.discord_webhook_url:
                allowlist |= {DISCORD_DOMAIN}
            if settings.delivery.webhook_url:
                host = urlsplit(settings.delivery.webhook_url).hostname
                if host:
                    allowlist |= {host.lower()}

        fetcher = build_fetcher(
            allowlist=allowlist,
            clock=clock,
            user_agent=settings.discovery.user_agent,
            timeout_s=settings.discovery.timeout_s,
            rate_per_minute=settings.discovery.rate_limit_per_minute,
            auth_token=settings.discovery.huggingface_token or None,
        )
        built_fetcher = fetcher
        lifecycle.on_shutdown("http-fetcher", built_fetcher.aclose)

        connectors.append(
            HuggingFaceModelsConnector(
                fetcher=fetcher, captures=capture_store, descriptor=HUGGINGFACE_MODELS
            )
        )

        discovery = DiscoveryService(
            connectors=connectors,
            unit_of_work=discovery_unit_of_work(session_factory),
            status=SqlConnectorStatusRepository(session_factory),
            poll=PollSource(
                unit_of_work=discovery_unit_of_work(session_factory),
                status=SqlConnectorStatusRepository(session_factory),
                clock=clock,
            ),
        )
        catalog_uow = catalog_unit_of_work(session_factory, clock)
        catalog = CatalogService(
            unit_of_work=catalog_uow,
            register=RegisterModel(unit_of_work=catalog_uow, clock=clock),
        )
        competition = CompetitionService()

        senders: list[MessageSender] = []
        if settings.delivery.enabled:
            senders.append(
                TelegramSender(
                    fetcher,
                    bot_token=settings.delivery.telegram_bot_token,
                    chat_id=settings.delivery.telegram_chat_id,
                )
            )
            senders.append(
                DiscordSender(fetcher, webhook_url=settings.delivery.discord_webhook_url)
            )
            senders.append(GenericWebhookSender(fetcher, webhook_url=settings.delivery.webhook_url))

        notifications = SqlNotificationRepository(session_factory)
        delivery = DeliveryService(
            notify=NotifyReleases(
                senders=senders,
                notifications=notifications,
                rule=NotificationRule(
                    min_significance=settings.delivery.min_significance,
                    min_corroborations=settings.delivery.min_corroborations,
                    include_derivatives=settings.delivery.include_derivatives,
                    quiet=settings.delivery.quiet,
                ),
                clock=clock,
            ),
            notifications=notifications,
        )

    return Pipeline(
        fetcher=fetcher,
        discovery=discovery,
        catalog=catalog,
        competition=competition,
        delivery=delivery,
    )


def build_container(settings: Settings, role: Role) -> Container:
    clock: Clock = SystemClock()
    lifecycle = Lifecycle(grace_s=settings.worker.shutdown_grace_s, clock=clock)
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

    pipeline = _build_pipeline(
        settings,
        role,
        clock=clock,
        lifecycle=lifecycle,
        session_factory=session_factory,
        object_store=object_store,
    )

    _log.debug(
        "container.built",
        role=role.value,
        probes=[probe.name for probe in probes],
        connectors=(
            [source.source_id for source in pipeline.discovery.sources()]
            if pipeline.discovery
            else []
        ),
    )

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
        fetcher=pipeline.fetcher,
        discovery=pipeline.discovery,
        catalog=pipeline.catalog,
        competition=pipeline.competition,
        delivery=pipeline.delivery,
        probes=tuple(probes),
    )
