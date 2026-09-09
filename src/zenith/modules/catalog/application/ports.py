"""Catalog ports."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from zenith.modules.catalog.domain.entities import Model, Provider


class ProviderRepository(Protocol):
    async def find_by_slug(self, slug: str) -> Provider | None: ...

    async def upsert(self, provider: Provider) -> None: ...

    async def list_all(self) -> Sequence[Provider]: ...


class ModelRepository(Protocol):
    async def find_by_canonical_id(self, canonical_id: str) -> Model | None: ...

    async def upsert(self, model: Model) -> None: ...

    async def list_recent(
        self, *, limit: int, offset: int = 0, provider_slug: str | None = None
    ) -> Sequence[Model]: ...

    async def count(self, *, provider_slug: str | None = None) -> int: ...


class CatalogUnitOfWork(Protocol):
    """Provider and model commit together: a model row referencing a provider that was
    never committed is a foreign key violation waiting for the next request."""

    @property
    def providers(self) -> ProviderRepository: ...

    @property
    def models(self) -> ModelRepository: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> AbstractAsyncContextManager[CatalogUnitOfWork]: ...
