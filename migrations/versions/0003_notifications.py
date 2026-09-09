"""Notification delivery log.

Revision ID: 0003_notifications
Revises: 0002_discovery_and_catalog

One table, and the primary key is the whole point.

`idempotency_key` is `(channel, release_key)`. The application checks before sending,
but the check and the insert are not atomic across replicas, so this constraint is what
actually prevents a duplicate. A duplicated message destroys trust in the feed faster
than a missed one, and this is where that guarantee lives.

Rows are never deleted: a suppressed or failed notification is the only record of
something a person was *not* told about.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_notifications"
down_revision: str | None = "0002_discovery_and_catalog"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("idempotency_key", sa.String(length=400), nullable=False),
        sa.Column("release_key", sa.String(length=320), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("suppressed_reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("idempotency_key", name=op.f("pk_notifications")),
    )
    op.create_index(
        op.f("ix_notifications_release_key"), "notifications", ["release_key"], unique=False
    )
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"], unique=False)
    op.create_index("ix_notifications_state", "notifications", ["state"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_notifications_state", table_name="notifications")
    op.drop_index("ix_notifications_created_at", table_name="notifications")
    op.drop_index(op.f("ix_notifications_release_key"), table_name="notifications")
    op.drop_table("notifications")
