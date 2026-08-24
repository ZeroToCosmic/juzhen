"""Agent-local task ledger (SQLite). Mirrors pulled subtasks and execution state."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB_PATH = Path(os.getenv("AGENT_TASK_DB_PATH", "data/agent_tasks.db"))

TERMINAL_LOCAL = {"SUCCESS", "FAILED"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStore:
    def __init__(self, path: Path | str = DEFAULT_DB_PATH):
        self._path = Path(path)
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def initialize(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_tasks (
                    subtask_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL DEFAULT '',
                    account_id TEXT NOT NULL DEFAULT '',
                    profile_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'RECEIVED',
                    lease_generation INTEGER NOT NULL DEFAULT 0,
                    config_snapshot TEXT NOT NULL DEFAULT '{}',
                    received_at TEXT,
                    executed_at TEXT,
                    finished_at TEXT,
                    result TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_agent_tasks_status ON agent_tasks(status)"
            )

    def upsert_pulled(self, subtask: dict) -> None:
        snapshot = subtask.get("config_snapshot") or {}
        if not isinstance(snapshot, dict):
            snapshot = {}
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO agent_tasks (
                    subtask_id, task_id, account_id, profile_id, status,
                    lease_generation, config_snapshot, received_at
                ) VALUES (?, ?, ?, ?, 'RECEIVED', ?, ?, ?)
                ON CONFLICT(subtask_id) DO UPDATE SET
                    status = CASE
                        WHEN agent_tasks.status = 'SUCCESS' THEN 'SUCCESS'
                        ELSE 'RECEIVED'
                    END,
                    lease_generation = excluded.lease_generation,
                    profile_id = CASE WHEN excluded.profile_id = '' THEN agent_tasks.profile_id ELSE excluded.profile_id END,
                    config_snapshot = excluded.config_snapshot,
                    received_at = excluded.received_at
                """,
                (
                    subtask["subtask_id"],
                    str(subtask.get("task_id") or ""),
                    str(subtask.get("account_id") or ""),
                    str(subtask.get("profile_id") or ""),
                    int(subtask.get("lease_generation") or 0),
                    json.dumps(snapshot, ensure_ascii=False),
                    _now(),
                ),
            )

    def set_running(self, subtask_id: str) -> None:
        with self._lock, self._connect() as connection:
            connection.execute(
                "UPDATE agent_tasks SET status = 'RUNNING', executed_at = ? WHERE subtask_id = ?",
                (_now(), subtask_id),
            )

    def finish(self, subtask_id: str, status: str, result: dict) -> None:
        if status not in TERMINAL_LOCAL:
            status = "FAILED"
        with self._lock, self._connect() as connection:
            connection.execute(
                "UPDATE agent_tasks SET status = ?, finished_at = ?, result = ? WHERE subtask_id = ?",
                (status, _now(), json.dumps(result, ensure_ascii=False), subtask_id),
            )

    def list_pending(self) -> list[dict]:
        return self._rows("SELECT * FROM agent_tasks WHERE status IN ('RECEIVED', 'RUNNING') ORDER BY received_at")

    def list_tasks(self) -> list[dict]:
        return self._rows("SELECT * FROM agent_tasks ORDER BY received_at DESC")

    def get(self, subtask_id: str) -> dict | None:
        rows = self._rows("SELECT * FROM agent_tasks WHERE subtask_id = ?", (subtask_id,))
        return rows[0] if rows else None

    def _rows(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._lock, self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [self._row_to_dict(row) for row in rows]

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict:
        item = dict(row)
        for key in ("config_snapshot", "result"):
            raw = item.get(key)
            if raw:
                try:
                    item[key] = json.loads(raw)
                except (TypeError, ValueError):
                    item[key] = {}
        return item
