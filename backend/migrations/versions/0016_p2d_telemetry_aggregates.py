"""telemetry continuous aggregates, retention policies and received index

Revision ID: 0016_p2d_telemetry_aggregates
Revises: 0015_p2c_tenant_perms
Create Date: 2026-11-25
"""

from alembic import op

revision = "0016_p2d_telemetry_aggregates"
down_revision = "0015_p2c_tenant_perms"
branch_labels = None
depends_on = None

# view, bucket width, start offset, end offset, schedule interval
AGGREGATES = (
    ("reading_1m", "1 minute", "2 hours", "1 minute", "1 minute"),
    ("reading_1h", "1 hour", "3 days", "1 hour", "1 hour"),
    ("reading_1d", "1 day", "30 days", "1 day", "1 hour"),
)


def _is_postgresql() -> bool:
    return op.get_context().dialect.name == "postgresql"


def _create_view(view: str, width: str) -> None:
    op.execute(
        f"""
        CREATE MATERIALIZED VIEW IF NOT EXISTS {view}
        WITH (timescaledb.continuous, timescaledb.materialized_only=false) AS
        SELECT time_bucket('{width}', time) AS bucket,
               tenant_id,
               device_id,
               point_id,
               avg(value_double) AS avg,
               min(value_double) AS min,
               max(value_double) AS max,
               count(*) AS count
        FROM reading
        GROUP BY bucket, tenant_id, device_id, point_id
        WITH NO DATA
        """
    )


def _add_refresh_policy(view: str, start: str, end: str, schedule: str) -> None:
    # Refresh jobs point at the internal materialized hypertable, not the view.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1
                FROM timescaledb_information.jobs AS job
                WHERE job.proc_name = 'policy_refresh_continuous_aggregate'
                  AND (job.hypertable_name = '{view}'
                       OR job.hypertable_name IN (
                           SELECT aggregate.materialization_hypertable_name
                           FROM timescaledb_information.continuous_aggregates
                               AS aggregate
                           WHERE aggregate.view_name = '{view}'
                       ))
            ) THEN
                PERFORM add_continuous_aggregate_policy('{view}',
                    start_offset => INTERVAL '{start}',
                    end_offset => INTERVAL '{end}',
                    schedule_interval => INTERVAL '{schedule}'
                );
            END IF;
        END
        $$
        """
    )


def _add_retention_policy(target: str, drop_after: str) -> None:
    if target == "reading":
        matches = "job.hypertable_name = 'reading'"
    else:
        matches = (
            f"job.hypertable_name = '{target}' "
            "OR job.hypertable_name IN ("
            "SELECT aggregate.materialization_hypertable_name "
            "FROM timescaledb_information.continuous_aggregates AS aggregate "
            f"WHERE aggregate.view_name = '{target}')"
        )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1
                FROM timescaledb_information.jobs AS job
                WHERE job.proc_name = 'policy_retention'
                  AND ({matches})
            ) THEN
                PERFORM add_retention_policy('{target}', INTERVAL '{drop_after}');
            END IF;
        END
        $$
        """
    )


def upgrade() -> None:
    if not _is_postgresql():
        return

    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_reading_tenant_received "
        "ON reading (tenant_id, received_ts)"
    )
    for view, width, start, end, schedule in AGGREGATES:
        _create_view(view, width)
        _add_refresh_policy(view, start, end, schedule)
    _add_retention_policy("reading", "30 days")
    _add_retention_policy("reading_1m", "400 days")


def downgrade() -> None:
    if not _is_postgresql():
        return

    for view, *_ in AGGREGATES:
        op.execute(f"SELECT remove_continuous_aggregate_policy('{view}', if_exists => true)")
    op.execute("SELECT remove_retention_policy('reading', if_exists => true)")
    op.execute("SELECT remove_retention_policy('reading_1m', if_exists => true)")
    for view, *_ in AGGREGATES:
        op.execute(f"DROP MATERIALIZED VIEW IF EXISTS {view}")
    op.execute("DROP INDEX IF EXISTS ix_reading_tenant_received")
