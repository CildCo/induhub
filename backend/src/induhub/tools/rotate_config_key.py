"""Re-encrypt stored configuration with a new INDUHUB_CONFIG_KEY.

Run while the old key is still configured in the environment used to start
this process, and pass the same key as INDUHUB_OLD_CONFIG_KEY.

Example::

    INDUHUB_OLD_CONFIG_KEY="$OLD" INDUHUB_CONFIG_KEY="$NEW" \
        python -m induhub.tools.rotate_config_key --dry-run
    INDUHUB_OLD_CONFIG_KEY="$OLD" INDUHUB_CONFIG_KEY="$NEW" \
        python -m induhub.tools.rotate_config_key --yes

The tool writes only columns that already use the ``enc:v1:`` prefix. Rows
encrypted with an unrelated key are left untouched and reported.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from induhub.core.config import settings
from induhub.core.crypto import (
    ENCRYPTED_PREFIX,
    decrypt_text_with_key,
    encrypt_text_with_key,
)

COLUMNS = (
    ("driver_instance", "config"),
    ("driver_instance", "custom_flow"),
    ("driver_instance", "deployed_snapshot"),
    ("driver_instance", "collector_token_cipher"),
    ("driver_channel", "config"),
    ("driver_deploy", "snapshot"),
)


@dataclass
class RotateStats:
    rotated: int = 0
    skipped: int = 0
    failed: int = 0


def _raw_text(value) -> str | None:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    if isinstance(value, str):
        return value
    return None


def rotate(
    engine: Engine,
    old_key: str,
    new_key: str,
    *,
    dry_run: bool = False,
) -> RotateStats:
    stats = RotateStats()
    with engine.begin() as conn:
        for table, column in COLUMNS:
            rows = conn.execute(
                text(f'SELECT id, "{column}" FROM {table}')
            ).all()
            for row_id, value in rows:
                raw = _raw_text(value)
                if raw is None or not raw.startswith(ENCRYPTED_PREFIX):
                    stats.skipped += 1
                    continue
                try:
                    plain = decrypt_text_with_key(raw, old_key)
                except ValueError:
                    stats.failed += 1
                    continue
                if dry_run:
                    stats.rotated += 1
                    continue
                conn.execute(
                    text(
                        f'UPDATE {table} SET "{column}" = :value '
                        "WHERE id = :row_id"
                    ),
                    {
                        "value": encrypt_text_with_key(plain, new_key),
                        "row_id": row_id,
                    },
                )
                stats.rotated += 1
    return stats


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--old-key-env",
        default="INDUHUB_OLD_CONFIG_KEY",
        help="environment variable holding the current key",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()

    old_key = os.environ.get(args.old_key_env, "").strip()
    new_key = (settings.config_key or "").strip()
    if not old_key:
        print(f"{args.old_key_env} is empty", file=sys.stderr)
        return 2
    if not new_key:
        print("INDUHUB_CONFIG_KEY is empty", file=sys.stderr)
        return 2
    if old_key == new_key:
        print("old and new keys are identical", file=sys.stderr)
        return 2
    if not args.dry_run and not args.yes:
        print("refusing to write without --yes (use --dry-run to inspect)")
        return 2

    engine = create_engine(settings.database_url)
    stats = rotate(engine, old_key, new_key, dry_run=args.dry_run)
    print(
        f"rotated={stats.rotated} failed={stats.failed} skipped={stats.skipped}"
    )
    return 0 if stats.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
