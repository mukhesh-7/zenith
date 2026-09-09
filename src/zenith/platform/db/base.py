"""The declarative base and its naming convention.

Generic machinery only: `platform` may not import `modules` (R6), so no table that
belongs to a bounded context is defined here. Each module declares its own tables in
`modules/<x>/infrastructure/tables.py` against this base, which keeps the schema owned
by the context that understands it while still giving Alembic one metadata object.
"""

from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Deterministic constraint names. Without this, Alembic generates a downgrade that
# cannot drop a constraint PostgreSQL named for itself, and the first rollback fails.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
