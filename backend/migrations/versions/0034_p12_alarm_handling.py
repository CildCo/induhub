"""p12 alarm handling

Revision ID: 0034_p12_alarm_handling
Revises: 0033_p11_driver_trace
Create Date: 2026-12-02
"""

from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from alembic import op

revision = "0034_p12_alarm_handling"
down_revision = "0033_p11_driver_trace"
branch_labels = None
depends_on = None

_SLA_MINUTES = {"critical": 15, "warning": 60, "info": 240}


def _as_utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def upgrade() -> None:
    columns = [
        sa.Column(
            "assigned_to",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
        ),
        sa.Column(
            "assigned_by",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
        ),
        sa.Column(
            "assigned_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "sla_due_at", sa.DateTime(timezone=True), nullable=True
        ),
    ]
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("alarm") as batch:
            for column in columns:
                batch.add_column(column)
            batch.create_foreign_key(
                "fk_alarm_assigned_to_user",
                "user",
                ["assigned_to"],
                ["id"],
            )
            batch.create_foreign_key(
                "fk_alarm_assigned_by_user",
                "user",
                ["assigned_by"],
                ["id"],
            )
    else:
        for column in columns:
            op.add_column("alarm", column)
        op.create_foreign_key(
            "fk_alarm_assigned_to_user",
            "alarm",
            "user",
            ["assigned_to"],
            ["id"],
        )
        op.create_foreign_key(
            "fk_alarm_assigned_by_user",
            "alarm",
            "user",
            ["assigned_by"],
            ["id"],
        )
    op.create_index(
        "ix_alarm_tenant_assignee_status",
        "alarm",
        ["tenant_id", "assigned_to", "status"],
    )
    op.create_index(
        "ix_alarm_tenant_status_sla",
        "alarm",
        ["tenant_id", "status", "sla_due_at"],
    )
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, severity, first_triggered_at FROM alarm "
            "WHERE status <> 'resolved' AND sla_due_at IS NULL"
        )
    ).fetchall()
    for row in rows:
        minutes = _SLA_MINUTES.get(row.severity, _SLA_MINUTES["info"])
        due = _as_utc(row.first_triggered_at) + timedelta(minutes=minutes)
        connection.execute(
            sa.text("UPDATE alarm SET sla_due_at = :due WHERE id = :id"),
            {"due": due, "id": row.id},
        )


def downgrade() -> None:
    op.drop_index("ix_alarm_tenant_status_sla", table_name="alarm")
    op.drop_index("ix_alarm_tenant_assignee_status", table_name="alarm")
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("alarm") as batch:
            batch.drop_constraint(
                "fk_alarm_assigned_by_user", type_="foreignkey"
            )
            batch.drop_constraint(
                "fk_alarm_assigned_to_user", type_="foreignkey"
            )
            batch.drop_column("sla_due_at")
            batch.drop_column("assigned_at")
            batch.drop_column("assigned_by")
            batch.drop_column("assigned_to")
        return
    op.drop_constraint("fk_alarm_assigned_by_user", "alarm", type_="foreignkey")
    op.drop_constraint("fk_alarm_assigned_to_user", "alarm", type_="foreignkey")
    op.drop_column("alarm", "sla_due_at")
    op.drop_column("alarm", "assigned_at")
    op.drop_column("alarm", "assigned_by")
    op.drop_column("alarm", "assigned_to")
