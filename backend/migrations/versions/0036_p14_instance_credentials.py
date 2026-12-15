"""p14 per-instance collector credentials

Revision ID: 0036_p14_instance_credentials
Revises: 0035_p13_collector_runtime
Create Date: 2026-12-02
"""

import json
import secrets
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

from induhub.core.crypto import (
    ENCRYPTED_PREFIX,
    decrypt_json,
    encrypt_json,
    encrypt_text,
)

revision = "0036_p14_instance_credentials"
down_revision = "0035_p13_collector_runtime"
branch_labels = None
depends_on = None


def _plain(value):
    if isinstance(value, str):
        if value.startswith(ENCRYPTED_PREFIX):
            return None
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _encrypt_column(bind, table: str, column: str) -> None:
    rows = bind.execute(
        sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")
    ).fetchall()
    for row_id, value in rows:
        plain = _plain(value)
        if not isinstance(plain, dict):
            continue
        bind.execute(
            sa.text(
                f"UPDATE {table} SET {column} = CAST(:value AS JSON) WHERE id = :id"
            ),
            {"value": json.dumps(encrypt_json(plain)), "id": row_id},
        )


def _decrypt_column(bind, table: str, column: str) -> None:
    rows = bind.execute(
        sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")
    ).fetchall()
    for row_id, value in rows:
        if isinstance(value, str) and value.startswith(ENCRYPTED_PREFIX):
            bind.execute(
                sa.text(
                    f"UPDATE {table} SET {column} = CAST(:value AS JSON) WHERE id = :id"
                ),
                {"value": json.dumps(decrypt_json(value)), "id": row_id},
            )


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column("collector_token_cipher", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "driver_instance",
        sa.Column("collector_token_prefix", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "driver_instance",
        sa.Column(
            "collector_token_rotated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    bind = op.get_bind()
    _encrypt_column(bind, "driver_channel", "config")
    _encrypt_column(bind, "driver_instance", "config")
    _encrypt_column(bind, "driver_instance", "deployed_snapshot")
    rows = bind.execute(sa.text("SELECT id FROM driver_instance")).fetchall()
    now = datetime.now(UTC)
    for (instance_id,) in rows:
        token = "oc_" + secrets.token_urlsafe(32)
        bind.execute(
            sa.text(
                "UPDATE driver_instance SET collector_token_cipher = :cipher, "
                "collector_token_prefix = :prefix, "
                "collector_token_rotated_at = :rotated "
                "WHERE id = :id"
            ),
            {
                "cipher": encrypt_text(token),
                "prefix": token[:11],
                "rotated": now,
                "id": instance_id,
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    _decrypt_column(bind, "driver_instance", "deployed_snapshot")
    _decrypt_column(bind, "driver_instance", "config")
    _decrypt_column(bind, "driver_channel", "config")
    op.drop_column("driver_instance", "collector_token_rotated_at")
    op.drop_column("driver_instance", "collector_token_prefix")
    op.drop_column("driver_instance", "collector_token_cipher")
