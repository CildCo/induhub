"""SQLite WAL buffer for readings when the broker is unavailable."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path

logger = logging.getLogger("induhub.collector.buffer")


class ReadingBuffer:
    """Bounded FIFO of serialized reading batches on local disk."""

    def __init__(
        self,
        path: str,
        *,
        max_bytes: int = 10 * 1024**3,
        max_rows: int = 1_000_000,
    ) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.max_bytes = max(1, int(max_bytes))
        self.max_rows = max(1, int(max_rows))
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS buffer ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "batch_id TEXT NOT NULL UNIQUE,"
            "topic TEXT NOT NULL,"
            "payload TEXT NOT NULL,"
            "bytes INTEGER NOT NULL,"
            "created_at REAL NOT NULL)"
        )
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value INTEGER)"
        )
        self._conn.commit()
        self._rows = int(
            self._conn.execute("SELECT COUNT(*) FROM buffer").fetchone()[0]
        )
        self._bytes = int(
            self._conn.execute(
                "SELECT COALESCE(SUM(bytes), 0) FROM buffer"
            ).fetchone()[0]
        )
        self._dropped = int(self._meta("dropped", 0))

    def _meta(self, key: str, default: int) -> int:
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)
        ).fetchone()
        return default if row is None else int(row[0])

    def _set_meta(self, key: str, value: int) -> None:
        self._conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def enqueue(self, batch_id: str, topic: str, payload: dict) -> bool:
        raw = json.dumps(payload, ensure_ascii=False, default=str)
        size = len(raw.encode("utf-8"))
        with self._lock:
            try:
                cursor = self._conn.execute(
                    "INSERT OR IGNORE INTO buffer"
                    "(batch_id, topic, payload, bytes, created_at)"
                    " VALUES(?, ?, ?, ?, ?)",
                    (batch_id, topic, raw, size, time.time()),
                )
            except sqlite3.Error as exc:
                logger.warning("buffer enqueue failed: %s", exc)
                return False
            if cursor.rowcount:
                self._rows += 1
                self._bytes += size
            self._conn.commit()
            dropped = self._trim()
            if dropped:
                self._dropped += dropped
                self._set_meta("dropped", self._dropped)
                self._conn.commit()
            return True

    def _trim(self) -> int:
        dropped = 0
        while self._rows > self.max_rows or self._bytes > self.max_bytes:
            row = self._conn.execute(
                "SELECT id, bytes FROM buffer ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                break
            self._conn.execute("DELETE FROM buffer WHERE id = ?", (row[0],))
            self._rows -= 1
            self._bytes -= int(row[1])
            dropped += 1
        if dropped:
            self._conn.commit()
        return dropped

    def peek(self, limit: int = 200) -> list[tuple[int, str, str, str]]:
        with self._lock:
            return self._conn.execute(
                "SELECT id, batch_id, topic, payload FROM buffer"
                " ORDER BY id LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()

    def ack(self, ids: list[int]) -> None:
        if not ids:
            return
        with self._lock:
            placeholders = ",".join("?" for _ in ids)
            removed = int(
                self._conn.execute(
                    f"SELECT COALESCE(SUM(bytes), 0) FROM buffer"
                    f" WHERE id IN ({placeholders})",
                    ids,
                ).fetchone()[0]
            )
            self._conn.execute(
                f"DELETE FROM buffer WHERE id IN ({placeholders})", ids
            )
            self._conn.commit()
            self._rows = max(0, self._rows - len(ids))
            self._bytes = max(0, self._bytes - removed)

    def stats(self) -> dict:
        with self._lock:
            oldest = self._conn.execute(
                "SELECT MIN(created_at) FROM buffer"
            ).fetchone()[0]
            return {
                "depth": self._rows,
                "bytes": self._bytes,
                "oldest_age_seconds": round(time.time() - oldest, 1)
                if oldest
                else 0,
                "dropped": self._dropped,
            }

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
