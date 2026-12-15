"""p1b1 drop device status

Revision ID: 0006_p1b1_drop_device_status
Revises: 0005_p1b1_thing_model_lifecycle
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_p1b1_drop_device_status"
down_revision = "0005_p1b1_thing_model_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ``0005`` mapped the P0 column, but rows may have been written between the
    # two revisions. Re-apply the same mapping defensively before removing the
    # column so no lifecycle/connectivity state is lost. Terminal P0 states are
    # never reachable for connectivity, so they collapse to ``offline`` even if
    # a stale connectivity value said ``online``.
    op.execute(
        "UPDATE device SET "
        "lifecycle_status = CASE "
        "WHEN status IN ('disabled', 'retired') THEN status "
        "ELSE lifecycle_status END, "
        "connectivity_status = CASE "
        "WHEN status IN ('disabled', 'retired') THEN 'offline' "
        "WHEN status IN ('online', 'offline') THEN status "
        "ELSE COALESCE(connectivity_status, 'offline') END"
    )
    with op.batch_alter_table("device") as batch:
        batch.drop_column("status")
        # Align the schema with the ORM: device creation always writes the
        # lifecycle explicitly, and connectivity is now required.
        batch.alter_column("lifecycle_status", server_default=None)
        batch.alter_column("connectivity_status", nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("device") as batch:
        batch.add_column(
            sa.Column(
                "status",
                sa.String(16),
                nullable=False,
                server_default="offline",
            )
        )
    # Terminal lifecycle states are preserved; everything else falls back to
    # the connectivity value because the P0 column only knew online/offline.
    # The lifecycle/connectivity/model-version columns belong to 0005 and stay
    # in place; 0005's own downgrade removes them on the way back to 0004.
    op.execute(
        "UPDATE device SET status = CASE "
        "WHEN lifecycle_status IN ('disabled', 'retired') THEN lifecycle_status "
        "ELSE COALESCE(connectivity_status, 'offline') END"
    )
    with op.batch_alter_table("device") as batch:
        # P0 ``status`` was NOT NULL without a server default; restore that,
        # 0005's nullable connectivity, and 0005's lifecycle default.
        batch.alter_column("status", server_default=None)
        batch.alter_column("connectivity_status", nullable=True)
        batch.alter_column("lifecycle_status", server_default="active")
