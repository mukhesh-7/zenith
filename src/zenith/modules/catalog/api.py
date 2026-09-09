"""The catalog module's public surface."""

from __future__ import annotations

from collections.abc import Sequence

from zenith.modules.catalog.application.ports import UnitOfWorkFactory
from zenith.modules.catalog.application.register import RegisterModel
from zenith.modules.catalog.domain.draft import ModelDraft
from zenith.modules.catalog.domain.entities import Model, ModelStage, Provider, ProviderKind

__all__ = [
    "CatalogService",
    "Model",
    "ModelDraft",
    "ModelStage",
    "Provider",
    "ProviderKind",
]


class CatalogService:
    """ "What exactly is this thing?" — the module, as one object."""

    def __init__(self, *, unit_of_work: UnitOfWorkFactory, register: RegisterModel) -> None:
        self._unit_of_work = unit_of_work
        self._register = register

    async def register(self, draft: ModelDraft) -> Model:
        return await self._register(draft)

    async def register_many(self, drafts: Sequence[ModelDraft]) -> tuple[Model, ...]:
        return tuple([await self._register(draft) for draft in drafts])

    async def get_model(self, canonical_id: str) -> Model | None:
        async with self._unit_of_work() as uow:
            return await uow.models.find_by_canonical_id(canonical_id)

    async def list_models(
        self, *, limit: int = 50, offset: int = 0, provider_slug: str | None = None
    ) -> Sequence[Model]:
        async with self._unit_of_work() as uow:
            return await uow.models.list_recent(
                limit=limit, offset=offset, provider_slug=provider_slug
            )

    async def count_models(self, *, provider_slug: str | None = None) -> int:
        async with self._unit_of_work() as uow:
            return await uow.models.count(provider_slug=provider_slug)

    async def list_providers(self) -> Sequence[Provider]:
        async with self._unit_of_work() as uow:
            return await uow.providers.list_all()
