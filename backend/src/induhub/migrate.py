"""Apply Alembic migrations safely from concurrently starting pods.

``python -m induhub.migrate`` upgrades the database to ``head``. On PostgreSQL
it first takes a session-level advisory lock on a dedicated connection so that
API, worker and mqtt-worker init containers serialize instead of racing the
same migration. Other dialects (SQLite in tests and local development) skip the
lock and upgrade directly.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from induhub.core.config import settings

logger = logging.getLogger("induhub.migrate")

ADVISORY_LOCK_ID = 72110001


def _backend_root() -> Path:
    """Locate the directory that holds ``alembic.ini`` and ``migrations``.

    In a source checkout this is ``backend/``; in the container the image
    installs the package into site-packages but keeps both files in ``/app``.
    ``INDUHUB_ALEMBIC_DIR`` overrides the search when the layout differs.
    """
    override = os.environ.get("INDUHUB_ALEMBIC_DIR")
    candidates = [Path(override)] if override else []
    candidates.extend(
        [
            Path.cwd(),
            Path(__file__).resolve().parents[2],
            Path("/app"),
        ]
    )
    for root in candidates:
        if (root / "alembic.ini").is_file() and (root / "migrations").is_dir():
            return root
    raise RuntimeError(
        "cannot locate alembic.ini and migrations; set INDUHUB_ALEMBIC_DIR"
    )


def _logger() -> logging.Logger:
    # alembic's env.py calls fileConfig(disable_existing_loggers=True), which
    # turns off loggers created before the upgrade runs. Re-enable ours so the
    # success/failure line is always emitted.
    logger.disabled = False
    logger.setLevel(logging.INFO)
    return logger


def _alembic_config() -> Config:
    root = _backend_root()
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    config.set_main_option("sqlalchemy.url", settings.database_url)
    return config


def _acquire_advisory_lock(connection: Connection) -> None:
    _logger().info("acquiring migration advisory lock %s", ADVISORY_LOCK_ID)
    connection.execute(
        text("SELECT pg_advisory_lock(:lock_id)"),
        {"lock_id": ADVISORY_LOCK_ID},
    )


def _release_advisory_lock(connection: Connection) -> None:
    try:
        connection.execute(
            text("SELECT pg_advisory_unlock(:lock_id)"),
            {"lock_id": ADVISORY_LOCK_ID},
        )
    except Exception:
        # Closing the connection also drops the session lock; do not mask the
        # upgrade error with an unlock error.
        _logger().warning("could not release migration advisory lock", exc_info=True)


def migrate() -> None:
    config = _alembic_config()
    engine = create_engine(settings.database_url)
    lock_connection: Connection | None = None
    try:
        if engine.dialect.name == "postgresql":
            lock_connection = engine.connect()
            _acquire_advisory_lock(lock_connection)
        command.upgrade(config, "head")
    finally:
        if lock_connection is not None:
            try:
                _release_advisory_lock(lock_connection)
            finally:
                lock_connection.close()
        engine.dispose()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        migrate()
    except Exception:
        _logger().exception("database migration failed")
        return 1
    _logger().info("database migrations are up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
