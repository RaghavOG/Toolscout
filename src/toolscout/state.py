"""Pending write calls, the audit log and revoked tokens. Not a cache: keep it.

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

STOPPED = "Stopped before it finished. It may have done part of its work."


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
                db.execute("CREATE TABLE IF NOT EXISTS revoked (key TEXT PRIMARY KEY, at REAL)")
                # Databases made before tokens existed gain the new columns.
                for table, column in (("calls", "caller"), ("audit", "user")):
                    if column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                        try:
                            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
                        except sqlite3.OperationalError as error:  # another process added it first
                            if "duplicate column" not in str(error):
                                raise
                yield db
        finally:
            db.close()

    def audit(self, at: float, event: str, tool_id: str, call_id: str, user: str = "") -> None:
        with self._database() as db:
            db.execute("INSERT INTO audit (at, event, tool_id, call_id, user) VALUES (?, ?, ?, ?, ?)",
                       (at, event, tool_id, call_id, user))

    def history(self, limit: int) -> list[dict]:
        """Newest first."""
        with self._database() as db:
            return [dict(row) for row in db.execute("SELECT * FROM audit ORDER BY rowid DESC LIMIT ?", (limit,))]

    def add(self, call: dict) -> None:
        """call has id, tool_id, arguments, code, status, answer, created, caller. Keep them all."""
        with self._database() as db:
            db.execute("INSERT INTO calls (id, tool_id, arguments, code, status, answer, created, caller) VALUES "
                       "(:id, :tool_id, :arguments, :code, :status, :answer, :created, :caller)", call)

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

    def purge(self, before: float) -> tuple[int, int]:
        """Delete calls and audit rows older than this. Returns how many of each."""
        with self._database() as db:
            calls = db.execute("DELETE FROM calls WHERE created < ?", (before,)).rowcount
            events = db.execute("DELETE FROM audit WHERE at < ?", (before,)).rowcount
            db.commit()
            db.execute("VACUUM")  # rewrite the file, so deleted arguments do not stay readable in it
        return calls, events

    def revoke(self, key: str, at: float) -> None:
        with self._database() as db:
            db.execute("INSERT OR REPLACE INTO revoked VALUES (?, ?)", (key, at))

    def revoked_at(self, key: str) -> float | None:
        with self._database() as db:
            row = db.execute("SELECT at FROM revoked WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None


def _store(root: Path):
    choice = config.load(root)["storage"]["state"]
    return SqliteStore(root) if choice == "sqlite" else config.plugin(root, choice)(root)


def _oldest_allowed(root: Path) -> float:
    return time.time() - config.load(root)["run"]["approval_expiry"]


def audit(root: Path, event: str, tool_id: str, call_id: str = "", user: str = "") -> None:
    """Records what happened and for whom, never arguments or results."""
    # The user is only passed when known, so a store written without it keeps working.
    _store(root).audit(time.time(), event, tool_id, call_id, *([user] if user else []))


def history(root: Path, limit: int = 50) -> list[dict]:
    return _store(root).history(limit)


def create(root: Path, tool_id: str, arguments: dict, code: str, caller: dict | None = None) -> str:
    call_id = secrets.token_hex(8)
    _store(root).add({"id": call_id, "tool_id": tool_id, "arguments": json.dumps(arguments), "code": code,
                      "status": "pending", "answer": None, "created": time.time(),
                      "caller": json.dumps(caller) if caller else None})
    audit(root, "requested", tool_id, call_id, caller["user_id"] if caller else "")
    return call_id


def owner(call: dict) -> dict | None:
    """Who asked for a stored call: user_id, roles, token_id, issued. None if nobody was identified."""
    return json.loads(call["caller"]) if call.get("caller") else None


def purge(root: Path, days: int) -> tuple[int, int]:
    """Delete history older than this many days. Calls that can still be approved or running are kept."""
    if days < 1:
        raise config.ToolError("--days must be 1 or more")
    store = _store(root)
    if not hasattr(store, "purge"):
        raise config.ToolError("storage.state needs purge(before) to be used with `toolscout purge`.")
    live = _oldest_allowed(root) - config.load(root)["run"]["timeout"] - 60
    return store.purge(min(time.time() - days * 86400, live))


def revoke(root: Path, key: str) -> None:
    store = _store(root)
    if not hasattr(store, "revoke"):
        raise config.ToolError("storage.state needs revoke and revoked_at to revoke tokens.")
    store.revoke(key, time.time())


def revoked_at(root: Path, key: str) -> float | None:
    return _store(root).revoked_at(key)


def can_revoke(root: Path) -> bool:
    """Whether the configured store can remember revoked tokens."""
    store = _store(root)
    return hasattr(store, "revoke") and hasattr(store, "revoked_at")


def get(root: Path, call_id: str) -> dict | None:
    call = _store(root).get(call_id)
    if call and call["status"] == "pending" and call["created"] <= _oldest_allowed(root):
        call["status"] = "expired"
    # Nothing can still be running this long after it was asked for: whatever ran it was killed.
    if call and call["status"] == "running" and call["created"] <= (
            _oldest_allowed(root) - config.load(root)["run"]["timeout"] - 60):
        call.update(status="failed", answer=json.dumps(STOPPED))
    return call


def pending(root: Path) -> list[dict]:
    return _store(root).pending(_oldest_allowed(root))


def claim(root: Path, call_id: str, status: str) -> bool:
    """Move a pending call on. Only one caller can win."""
    return _store(root).claim(call_id, status, _oldest_allowed(root))


def finish(root: Path, call_id: str, status: str, answer) -> None:
    _store(root).finish(call_id, status, json.dumps(answer))
