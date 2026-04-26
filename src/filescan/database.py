"""SQLite persistence layer. See SPEC.md § Database Schema."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Optional

from .models import ClassificationResult, DiscoveredFile, FileStatus

SCHEMA_VERSION = 1

DDL = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    path          TEXT NOT NULL UNIQUE,
    filename      TEXT NOT NULL,
    extension     TEXT NOT NULL,
    file_group    TEXT NOT NULL,
    size_bytes    INTEGER NOT NULL,
    mtime_utc     TEXT NOT NULL,
    sha256        TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending',
    error_msg     TEXT,
    discovered_at TEXT NOT NULL,
    processed_at  TEXT
);

CREATE TABLE IF NOT EXISTS file_metadata (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id  INTEGER NOT NULL REFERENCES files(id),
    key      TEXT NOT NULL,
    value    TEXT
);

CREATE TABLE IF NOT EXISTS classifications (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id       INTEGER NOT NULL REFERENCES files(id),
    category      TEXT NOT NULL,
    subcategory   TEXT,
    confidence    REAL NOT NULL,
    description   TEXT,
    model         TEXT NOT NULL,
    raw_response  TEXT,
    classified_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id  INTEGER NOT NULL REFERENCES files(id),
    tag      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flags (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id  INTEGER NOT NULL REFERENCES files(id),
    flag     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_files_sha256 ON files(sha256);
CREATE INDEX IF NOT EXISTS idx_files_status ON files(status);
CREATE INDEX IF NOT EXISTS idx_files_group  ON files(file_group);
CREATE INDEX IF NOT EXISTS idx_tags_file    ON tags(file_id);
CREATE INDEX IF NOT EXISTS idx_flags_file   ON flags(file_id);
CREATE INDEX IF NOT EXISTS idx_class_file   ON classifications(file_id);
"""


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: Optional[sqlite3.Connection] = None

    def connect(self) -> None:
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection, None, None]:
        assert self._conn is not None
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def _migrate(self) -> None:
        assert self._conn is not None
        self._conn.executescript(DDL)
        row = self._conn.execute("SELECT version FROM schema_version").fetchone()
        if row is None:
            self._conn.execute("INSERT INTO schema_version VALUES (?)", (SCHEMA_VERSION,))
            self._conn.commit()

    # --- File records ---

    def upsert_file(self, f: DiscoveredFile) -> int:
        assert self._conn is not None
        now = _now()
        cur = self._conn.execute(
            """
            INSERT INTO files (path, filename, extension, file_group, size_bytes,
                               mtime_utc, sha256, status, discovered_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            ON CONFLICT(path) DO UPDATE SET
                size_bytes    = excluded.size_bytes,
                mtime_utc     = excluded.mtime_utc,
                sha256        = excluded.sha256,
                discovered_at = excluded.discovered_at
            RETURNING id
            """,
            (f.path, f.filename, f.extension, f.file_group.value,
             f.size_bytes, f.mtime_utc.isoformat(), f.sha256, now),
        )
        row = cur.fetchone()
        self._conn.commit()
        return row[0]

    def get_file_status(self, sha256: str) -> Optional[str]:
        assert self._conn is not None
        row = self._conn.execute(
            "SELECT status FROM files WHERE sha256 = ?", (sha256,)
        ).fetchone()
        return row["status"] if row else None

    def set_status(self, file_id: int, status: FileStatus, error_msg: Optional[str] = None) -> None:
        assert self._conn is not None
        processed_at = _now() if status in (FileStatus.done, FileStatus.error) else None
        self._conn.execute(
            "UPDATE files SET status = ?, error_msg = ?, processed_at = ? WHERE id = ?",
            (status.value, error_msg, processed_at, file_id),
        )
        self._conn.commit()

    def reset_to_pending(self, errors_only: bool = False) -> int:
        assert self._conn is not None
        if errors_only:
            cur = self._conn.execute(
                "UPDATE files SET status = 'pending', error_msg = NULL WHERE status = 'error'"
            )
        else:
            cur = self._conn.execute(
                "UPDATE files SET status = 'pending', error_msg = NULL WHERE status != 'skipped'"
            )
        self._conn.commit()
        return cur.rowcount

    # --- Metadata ---

    def save_metadata(self, file_id: int, metadata: dict[str, str]) -> None:
        assert self._conn is not None
        self._conn.execute("DELETE FROM file_metadata WHERE file_id = ?", (file_id,))
        self._conn.executemany(
            "INSERT INTO file_metadata (file_id, key, value) VALUES (?, ?, ?)",
            [(file_id, k, v) for k, v in metadata.items()],
        )
        self._conn.commit()

    # --- Classification ---

    def save_classification(self, file_id: int, result: ClassificationResult) -> None:
        assert self._conn is not None
        with self.transaction() as conn:
            conn.execute("DELETE FROM classifications WHERE file_id = ?", (file_id,))
            conn.execute("DELETE FROM tags WHERE file_id = ?", (file_id,))
            conn.execute("DELETE FROM flags WHERE file_id = ?", (file_id,))

            conn.execute(
                """
                INSERT INTO classifications
                    (file_id, category, subcategory, confidence, description,
                     model, raw_response, classified_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (file_id, result.category.value, result.subcategory, result.confidence,
                 result.description, result.model, result.raw_response, _now()),
            )
            conn.executemany(
                "INSERT INTO tags (file_id, tag) VALUES (?, ?)",
                [(file_id, t) for t in result.tags],
            )
            conn.executemany(
                "INSERT INTO flags (file_id, flag) VALUES (?, ?)",
                [(file_id, fl) for fl in result.flags],
            )

    # --- Reporting ---

    def status_summary(self) -> dict[str, int]:
        assert self._conn is not None
        rows = self._conn.execute(
            "SELECT status, COUNT(*) as n FROM files GROUP BY status"
        ).fetchall()
        return {r["status"]: r["n"] for r in rows}

    def category_summary(self) -> list[sqlite3.Row]:
        assert self._conn is not None
        return self._conn.execute(
            """
            SELECT c.category, c.subcategory, COUNT(*) as n
            FROM classifications c
            JOIN files f ON f.id = c.file_id
            WHERE f.status = 'done'
            GROUP BY c.category, c.subcategory
            ORDER BY c.category, n DESC
            """
        ).fetchall()

    def all_results(self) -> list[sqlite3.Row]:
        assert self._conn is not None
        return self._conn.execute(
            """
            SELECT f.path, f.filename, f.extension, f.file_group, f.size_bytes,
                   f.mtime_utc, f.status, f.error_msg,
                   c.category, c.subcategory, c.confidence, c.description,
                   GROUP_CONCAT(DISTINCT t.tag)  AS tags,
                   GROUP_CONCAT(DISTINCT fl.flag) AS flags
            FROM files f
            LEFT JOIN classifications c ON c.file_id = f.id
            LEFT JOIN tags t ON t.file_id = f.id
            LEFT JOIN flags fl ON fl.file_id = f.id
            GROUP BY f.id
            ORDER BY c.category, c.subcategory, f.filename
            """
        ).fetchall()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
