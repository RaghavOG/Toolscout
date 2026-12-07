"""Pending write calls and the audit log. Not a cache: keep it.

SQLite by default. To use your own database set [storage] state = "module:factory";
factory(root) must return an object with the same methods as SqliteStore.
"""

import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from toolscout import config


class SqliteStore:
    def __init__(self, root: Path):
        self.path = config.directory(root) / "state.db"

    @contextmanager
    def _database(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, tool_id TEXT, arguments TEXT, "
                           "code TEXT, status TEXT, answer TEXT, created REAL)")
                db.execute("CREATE TABLE IF NOT EXISTS audit (at REAL, event TEXT, tool_id TEXT, call_id TEXT)")
                yield db
        finally:
            db.close()

    def audit(self, at: float, event: str, tool_id: str, call_id: str) -> None:
        with self._database() as db:
            db.execute("INSERT INTO audit VALUES (?, ?, ?, ?)", (at, event, tool_id, call_id))

    def history(self, limit: int) -> list[dict]:
        """Newest first."""
        with self._database() as db:
            return [dict(row) for row in db.execute("SELECT * FROM audit ORDER BY rowid DESC LIMIT ?", (limit,))]

    def add(self, call: dict) -> None:
        """call has id, tool_id, arguments, code, status, answer, created."""
        with self._database() as db:
            db.execute("INSERT INTO calls VALUES (:id, :tool_id, :arguments, :code, :status, :answer, :created)", call)

    def get(self, call_id: str) -> dict | None:
        with self._database() as db:
            row = db.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
        return dict(row) if row else None

    def pending(self, since: float) -> list[dict]:
        with self._database() as db:
            rows = db.execute("SELECT * FROM calls WHERE status = 'pending' AND created > ? ORDER BY created", (since,))
            return [dict(row) for row in rows]

    def claim(self, call_id: str, status: str, since: float) -> bool:
        """Must be atomic: only one caller may get True, so a call runs at most once."""
        with self._database() as db:
            changed = db.execute("UPDATE calls SET status = ? WHERE id = ? AND status = 'pending' AND created > ?",
                                 (status, call_id, since))
            return changed.rowcount == 1

    def finish(self, call_id: str, status: str, answer: str) -> None:
        with self._database() as db:
            db.execute("UPDATE calls SET status = ?, answer = ? WHERE id = ?", (status, answer, call_id))


def _store(root: Path):
    choice = config.load(root)["storage"]["state"]
    return SqliteStore(root) if choice == "sqlite" else config.plugin(root, choice)(root)


def _oldest_allowed(root: Path) -> float:
    return time.time() - config.load(root)["run"]["approval_expiry"]


def audit(root: Path, event: str, tool_id: str, call_id: str = "") -> None:
    """Records what happened, never arguments or results."""
    _store(root).audit(time.time(), event, tool_id, call_id)


def history(root: Path, limit: int = 50) -> list[dict]:
    return _store(root).history(limit)


def create(root: Path, tool_id: str, arguments: dict, code: str) -> str:
    call_id = secrets.token_hex(8)
    _store(root).add({"id": call_id, "tool_id": tool_id, "arguments": json.dumps(arguments), "code": code,
                      "status": "pending", "answer": None, "created": time.time()})
    audit(root, "requested", tool_id, call_id)
    return call_id


def get(root: Path, call_id: str) -> dict | None:
    call = _store(root).get(call_id)
    if call and call["status"] == "pending" and call["created"] <= _oldest_allowed(root):
        call["status"] = "expired"
    return call


def pending(root: Path) -> list[dict]:
    return _store(root).pending(_oldest_allowed(root))


def claim(root: Path, call_id: str, status: str) -> bool:
    """Move a pending call on. Only one caller can win."""
    return _store(root).claim(call_id, status, _oldest_allowed(root))


def finish(root: Path, call_id: str, status: str, answer) -> None:
    _store(root).finish(call_id, status, json.dumps(answer))
