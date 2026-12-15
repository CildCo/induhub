"""p2a device certificates

Revision ID: 0012_p2a_device_certificates
Revises: 0011_p1c1_drivers
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0012_p2a_device_certificates"
down_revision = "0011_p1c1_drivers"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "device_certificate",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("serial", sa.String(64), nullable=False),
        sa.Column("subject_cn", sa.String(64), nullable=False),
        sa.Column("fingerprint_sha256", sa.String(64), nullable=False),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=False),
        sa.Column("not_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoke_reason", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", BIGINT, nullable=True),
        sa.UniqueConstraint("serial", name="uq_device_certificate_serial"),
        sa.UniqueConstraint("subject_cn", name="uq_device_certificate_subject_cn"),
        sa.UniqueConstraint(
            "fingerprint_sha256", name="uq_device_certificate_fingerprint"
        ),
    )
    op.create_index(
        "ix_device_certificate_tenant_id", "device_certificate", ["tenant_id"]
    )
    op.create_index(
        "ix_device_certificate_device_id", "device_certificate", ["device_id"]
    )
    op.create_index(
        "ix_device_certificate_tenant_device",
        "device_certificate",
        ["tenant_id", "device_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_device_certificate_tenant_device", table_name="device_certificate"
    )
    op.drop_index(
        "ix_device_certificate_device_id", table_name="device_certificate"
    )
    op.drop_index(
        "ix_device_certificate_tenant_id", table_name="device_certificate"
    )
    op.drop_table("device_certificate")
