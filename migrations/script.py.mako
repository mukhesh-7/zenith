"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Created: ${create_date}

Review checklist:

  · Backward compatible? Old and new versions run simultaneously during a rolling
    deploy, so expand now and contract in a later release.
  · Lock impact? Index an existing table with postgresql_concurrently=True inside
    op.get_context().autocommit_block().
  · One concern per migration.
  · Production rolls forward with a fix; downgrade is for local development.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}
revision: str = ${repr(up_revision)}
down_revision: str | None = ${repr(down_revision)}
branch_labels: str | Sequence[str] | None = ${repr(branch_labels)}
depends_on: str | Sequence[str] | None = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
