"""
state_manager.py — SQLite persistence for messages, assignments, and user context.
"""

import logging
import sqlite3
from datetime import datetime, timezone
from typing import List, Optional

logger = logging.getLogger(__name__)


class StateManager:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def init_db(self) -> None:
        """Create all tables if they don't exist."""
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS messages (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    role      TEXT    NOT NULL,
                    content   TEXT    NOT NULL,
                    timestamp TEXT    NOT NULL,
                    read      INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS assignments (
                    id               TEXT    PRIMARY KEY,
                    course_id        TEXT    NOT NULL,
                    course_name      TEXT,
                    name             TEXT    NOT NULL,
                    due_at           TEXT,
                    points           REAL,
                    html_url         TEXT,
                    status           TEXT    NOT NULL DEFAULT 'pending',
                    last_notified_at TEXT,
                    updated_at       TEXT    NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_context (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    key        TEXT    NOT NULL UNIQUE,
                    value      TEXT    NOT NULL,
                    updated_at TEXT    NOT NULL
                );
            """)
        logger.info("Database initialized.")

    # ── Messages ────────────────────────────────────────────────────────────

    def add_message(self, role: str, content: str) -> int:
        """Insert a message and return its new id."""
        ts = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO messages (role, content, timestamp) VALUES (?, ?, ?)",
                (role, content, ts),
            )
            return cur.lastrowid

    def get_messages(self, limit: Optional[int] = None) -> List[dict]:
        """Return messages ordered by timestamp ascending."""
        sql = "SELECT id, role, content, timestamp, read FROM messages ORDER BY id ASC"
        params = ()
        if limit:
            sql = (
                "SELECT id, role, content, timestamp, read FROM messages "
                "ORDER BY id DESC LIMIT ? "
            )
            # We'll wrap to get ASC order
            sql = f"SELECT * FROM ({sql}) ORDER BY id ASC"
            params = (limit,)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def get_recent_messages(self, n: int = 20) -> List[dict]:
        return self.get_messages(limit=n)

    # ── Assignments ─────────────────────────────────────────────────────────

    def upsert_assignments(self, assignments: List[dict]) -> None:
        """Insert or update assignments. Preserves existing status."""
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for a in assignments:
                conn.execute(
                    """
                    INSERT INTO assignments
                        (id, course_id, course_name, name, due_at, points, html_url, status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    ON CONFLICT(id) DO UPDATE SET
                        course_name = excluded.course_name,
                        name        = excluded.name,
                        due_at      = excluded.due_at,
                        points      = excluded.points,
                        html_url    = excluded.html_url,
                        updated_at  = excluded.updated_at
                    """,
                    (
                        a["id"],
                        a["course_id"],
                        a.get("course_name"),
                        a["name"],
                        a.get("due_at"),
                        a.get("points"),
                        a.get("html_url"),
                        now,
                    ),
                )
        logger.info(f"Upserted {len(assignments)} assignments.")

    def get_pending_assignments(self) -> List[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM assignments WHERE status = 'pending' ORDER BY due_at ASC NULLS LAST"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_all_assignments(self) -> List[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM assignments ORDER BY due_at ASC NULLS LAST"
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_submitted(self, assignment_ids: List[str]) -> None:
        if not assignment_ids:
            return
        placeholders = ",".join("?" * len(assignment_ids))
        with self._connect() as conn:
            conn.execute(
                f"UPDATE assignments SET status = 'submitted' WHERE id IN ({placeholders})",
                assignment_ids,
            )

    def mark_last_notified(self, assignment_ids: List[str]) -> None:
        if not assignment_ids:
            return
        now = datetime.now(timezone.utc).isoformat()
        placeholders = ",".join("?" * len(assignment_ids))
        with self._connect() as conn:
            conn.execute(
                f"UPDATE assignments SET last_notified_at = ? WHERE id IN ({placeholders})",
                [now] + assignment_ids,
            )

    # ── User context ─────────────────────────────────────────────────────────

    def set_context(self, key: str, value: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_context (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now),
            )

    def get_all_context(self) -> List[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, key, value, updated_at FROM user_context ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]
