"""p2b OTA packages, uploads, jobs and targets

Revision ID: 0013_p2b_ota
Revises: 0012_p2a_device_certificates
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0013_p2b_ota"
down_revision = "0012_p2a_device_certificates"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "ota_package",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("signature", sa.String(128), nullable=False),
        sa.Column("storage_path", sa.String(255), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", BIGINT, nullable=True),
    )
    op.create_index("ix_ota_package_tenant_id", "ota_package", ["tenant_id"])

    op.create_table(
        "ota_upload",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("received_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_path", sa.String(255), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", BIGINT, nullable=True),
    )
    op.create_index("ix_ota_upload_tenant_id", "ota_upload", ["tenant_id"])

    op.create_table(
        "ota_job",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column(
            "package_id", BIGINT, sa.ForeignKey("ota_package.id"), nullable=False
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("rollout_percent", sa.Integer(), nullable=False),
        sa.Column("batch_size", sa.Integer(), nullable=False),
        sa.Column("batch_index", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", BIGINT, nullable=True),
    )
    op.create_index("ix_ota_job_tenant_id", "ota_job", ["tenant_id"])
    op.create_index("ix_ota_job_package_id", "ota_job", ["package_id"])

    op.create_table(
        "ota_target",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("job_id", BIGINT, sa.ForeignKey("ota_job.id"), nullable=False),
        sa.Column(
            "device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False
        ),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(512), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("job_id", "device_id", name="uq_ota_target_job_device"),
    )
    op.create_index("ix_ota_target_tenant_id", "ota_target", ["tenant_id"])
    op.create_index("ix_ota_target_job_id", "ota_target", ["job_id"])
    op.create_index("ix_ota_target_device_id", "ota_target", ["device_id"])


def downgrade() -> None:
    op.drop_index("ix_ota_target_device_id", table_name="ota_target")
    op.drop_index("ix_ota_target_job_id", table_name="ota_target")
    op.drop_index("ix_ota_target_tenant_id", table_name="ota_target")
    op.drop_table("ota_target")

    op.drop_index("ix_ota_job_package_id", table_name="ota_job")
    op.drop_index("ix_ota_job_tenant_id", table_name="ota_job")
    op.drop_table("ota_job")

    op.drop_index("ix_ota_upload_tenant_id", table_name="ota_upload")
    op.drop_table("ota_upload")

    op.drop_index("ix_ota_package_tenant_id", table_name="ota_package")
    op.drop_table("ota_package")
