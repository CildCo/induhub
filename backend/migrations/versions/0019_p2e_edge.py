"""p2e edge nodes, metrics, tasks and logs

Revision ID: 0019_p2e_edge
Revises: 0018_p2d_dashboard_perms
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0019_p2e_edge"
down_revision = "0018_p2d_dashboard_perms"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "edge_node",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "site_id", BIGINT, sa.ForeignKey("site.id"), nullable=True
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column(
            "status", sa.String(16), nullable=False, server_default="offline"
        ),
        sa.Column("version", sa.String(32), nullable=False, server_default=""),
        sa.Column("capabilities", sa.JSON(), nullable=False),
        sa.Column("token_hash", sa.String(255), nullable=False),
        sa.Column(
            "desired_revision",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "maintenance_mode",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "code", name="uq_edge_node_tenant_code"
        ),
    )
    op.create_index("ix_edge_node_tenant_id", "edge_node", ["tenant_id"])
    op.create_index(
        "ix_edge_node_tenant_status", "edge_node", ["tenant_id", "status"]
    )

    op.create_table(
        "edge_metric",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "node_id",
            BIGINT,
            sa.ForeignKey("edge_node.id"),
            nullable=False,
        ),
        sa.Column("time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cpu", sa.Float(), nullable=True),
        sa.Column("memory", sa.Float(), nullable=True),
        sa.Column("storage", sa.Float(), nullable=True),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("disk_free", sa.BigInteger(), nullable=True),
    )
    op.create_index("ix_edge_metric_tenant_id", "edge_metric", ["tenant_id"])
    op.create_index("ix_edge_metric_node_id", "edge_metric", ["node_id"])
    op.create_index("ix_edge_metric_time", "edge_metric", ["time"])

    op.create_table(
        "edge_task",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "node_id",
            BIGINT,
            sa.ForeignKey("edge_node.id"),
            nullable=False,
        ),
        sa.Column(
            "instance_id",
            BIGINT,
            sa.ForeignKey("driver_instance.id"),
            nullable=False,
        ),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column(
            "status", sa.String(16), nullable=False, server_default="pending"
        ),
        sa.Column(
            "progress", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("error", sa.String(512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_edge_task_tenant_id", "edge_task", ["tenant_id"])
    op.create_index("ix_edge_task_node_id", "edge_task", ["node_id"])

    op.create_table(
        "edge_log",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "node_id",
            BIGINT,
            sa.ForeignKey("edge_node.id"),
            nullable=False,
        ),
        sa.Column(
            "instance_id",
            BIGINT,
            sa.ForeignKey("driver_instance.id"),
            nullable=False,
        ),
        sa.Column("time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("line", sa.String(1024), nullable=False),
    )
    op.create_index("ix_edge_log_tenant_id", "edge_log", ["tenant_id"])
    op.create_index("ix_edge_log_node_id", "edge_log", ["node_id"])
    op.create_index("ix_edge_log_time", "edge_log", ["time"])

    with op.batch_alter_table(
        "driver_instance",
        naming_convention={
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
        },
    ) as batch:
        batch.add_column(
            sa.Column(
                "edge_node_id",
                BIGINT,
                sa.ForeignKey(
                    "edge_node.id", name="fk_driver_instance_edge_node_id"
                ),
                nullable=True,
            )
        )
    op.create_index(
        "ix_driver_instance_edge_node_id",
        "driver_instance",
        ["edge_node_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_driver_instance_edge_node_id", table_name="driver_instance"
    )
    with op.batch_alter_table(
        "driver_instance",
        naming_convention={
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
        },
    ) as batch:
        batch.drop_column("edge_node_id")

    op.drop_index("ix_edge_log_time", table_name="edge_log")
    op.drop_index("ix_edge_log_node_id", table_name="edge_log")
    op.drop_index("ix_edge_log_tenant_id", table_name="edge_log")
    op.drop_table("edge_log")

    op.drop_index("ix_edge_task_node_id", table_name="edge_task")
    op.drop_index("ix_edge_task_tenant_id", table_name="edge_task")
    op.drop_table("edge_task")

    op.drop_index("ix_edge_metric_time", table_name="edge_metric")
    op.drop_index("ix_edge_metric_node_id", table_name="edge_metric")
    op.drop_index("ix_edge_metric_tenant_id", table_name="edge_metric")
    op.drop_table("edge_metric")

    op.drop_index("ix_edge_node_tenant_status", table_name="edge_node")
    op.drop_index("ix_edge_node_tenant_id", table_name="edge_node")
    op.drop_table("edge_node")
