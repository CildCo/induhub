"""p3 sso oidc providers

Revision ID: 0026_p3_sso
Revises: 0025_p3_device_packages
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0026_p3_sso"
down_revision = "0025_p3_device_packages"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "sso_provider",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("issuer", sa.String(512), nullable=False),
        sa.Column("client_id", sa.String(255), nullable=False),
        sa.Column("client_secret_encrypted", sa.Text(), nullable=False),
        sa.Column(
            "scopes",
            sa.String(255),
            nullable=False,
            server_default="openid email profile",
        ),
        sa.Column("default_role_code", sa.String(64), nullable=True),
        sa.Column(
            "auto_create_users",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "code", name="uq_sso_provider_tenant_code"
        ),
    )
    op.create_index(
        "ix_sso_provider_tenant_id", "sso_provider", ["tenant_id"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_sso_provider_tenant_id", table_name="sso_provider"
    )
    op.drop_table("sso_provider")
