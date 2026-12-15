"""p1b2a shadow events

Revision ID: 0007_p1b2a_shadow_events
Revises: 0006_p1b1_drop_device_status
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_p1b2a_shadow_events"
down_revision = "0006_p1b1_drop_device_status"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "device_shadow",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False),
        sa.Column("reported", sa.JSON(), nullable=False),
        sa.Column("desired", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_device_shadow_tenant_id", "device_shadow", ["tenant_id"])
    op.create_index(
        "ix_device_shadow_device_id", "device_shadow", ["device_id"], unique=True
    )

    op.create_table(
        "device_event",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False),
        sa.Column("event_key", sa.String(64), nullable=False),
        sa.Column("level", sa.String(16), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("device_ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_ts", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "device_id", "event_key", "device_ts", name="uq_device_event"
        ),
    )
    op.create_index("ix_device_event_tenant_id", "device_event", ["tenant_id"])
    op.create_index("ix_device_event_device_id", "device_event", ["device_id"])
    op.create_index("ix_device_event_device_ts", "device_event", ["device_ts"])
    op.create_index(
        "ix_device_event_tenant_device_ts",
        "device_event",
        ["tenant_id", "device_id", "device_ts"],
    )

    op.create_table(
        "mqtt_outbox",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("topic", sa.String(255), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("qos", sa.Integer(), nullable=False),
        sa.Column("retain", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_mqtt_outbox_tenant_id", "mqtt_outbox", ["tenant_id"])
    op.create_index("ix_mqtt_outbox_topic", "mqtt_outbox", ["topic"])
    op.create_index("ix_mqtt_outbox_published_at", "mqtt_outbox", ["published_at"])


def downgrade() -> None:
    op.drop_index("ix_mqtt_outbox_published_at", table_name="mqtt_outbox")
    op.drop_index("ix_mqtt_outbox_topic", table_name="mqtt_outbox")
    op.drop_index("ix_mqtt_outbox_tenant_id", table_name="mqtt_outbox")
    op.drop_table("mqtt_outbox")

    op.drop_index("ix_device_event_tenant_device_ts", table_name="device_event")
    op.drop_index("ix_device_event_device_ts", table_name="device_event")
    op.drop_index("ix_device_event_device_id", table_name="device_event")
    op.drop_index("ix_device_event_tenant_id", table_name="device_event")
    op.drop_table("device_event")

    op.drop_index("ix_device_shadow_device_id", table_name="device_shadow")
    op.drop_index("ix_device_shadow_tenant_id", table_name="device_shadow")
    op.drop_table("device_shadow")
