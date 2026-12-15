"""grant rules, alarms and notifications to existing tenant admins

Revision ID: 0015_p2c_tenant_perms
Revises: 0014_p2c_rules
Create Date: 2026-11-24

This data migration reads existing ``role`` rows and therefore requires
Alembic online mode.  ``alembic upgrade --sql`` (offline mode) cannot inspect
rows and will not backfill permissions; operators using offline SQL generation
must apply the equivalent UPDATEs separately.
"""

import sqlalchemy as sa
from alembic import context, op

revision = "0015_p2c_tenant_perms"
down_revision = "0014_p2c_rules"
branch_labels = None
depends_on = None

NEW_PERMISSIONS = ("rule.*", "alarm.*", "notification.*")


def _role_table() -> sa.TableClause:
    return sa.table(
        "role",
        sa.column("id", sa.Integer()),
        sa.column("code", sa.String()),
        sa.column("permissions", sa.JSON()),
    )


def _backfill() -> None:
    role = _role_table()
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(role.c.id, role.c.permissions).where(
            role.c.code == "tenant_admin"
        )
    ).all()
    for role_id, permissions in rows:
        current = list(permissions or [])
        changed = False
        for permission in NEW_PERMISSIONS:
            if permission not in current:
                current.append(permission)
                changed = True
        if changed:
            connection.execute(
                sa.update(role)
                .where(role.c.id == role_id)
                .values(permissions=current)
            )


def upgrade() -> None:
    if context.is_offline_mode():
        # The backfill reads existing role rows; offline SQL generation cannot
        # inspect them. Operators must apply the equivalent UPDATEs manually.
        return
    _backfill()


def downgrade() -> None:
    # Permission data is left untouched: this migration cannot distinguish
    # grants it added from pre-existing operator grants, so removing them
    # would be destructive.
    pass
