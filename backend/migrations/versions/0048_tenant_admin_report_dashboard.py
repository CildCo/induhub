"""Grant dashboard and report scopes to existing tenant administrators."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0048_tenant_admin_scopes"
down_revision = "0047_p25_advanced_ops"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    metadata = sa.MetaData()
    role = sa.Table(
        "role",
        metadata,
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("code", sa.String(length=64)),
        sa.Column("permissions", sa.JSON()),
    )
    rows = bind.execute(
        sa.select(role.c.id, role.c.permissions).where(role.c.code == "tenant_admin")
    ).fetchall()
    for role_id, permissions in rows:
        current = list(permissions or [])
        changed = False
        for scope in ("dashboard.*", "report.*"):
            prefix = scope[:-1]
            if not any(
                item == "*" or item == scope or item.startswith(prefix)
                for item in current
            ):
                current.append(scope)
                changed = True
        if changed:
            bind.execute(
                role.update().where(role.c.id == role_id).values(permissions=current)
            )


def downgrade() -> None:
    # Removing the scopes could strip access an operator granted later; keep
    # the data and let the next upgrade leave it untouched.
    pass
