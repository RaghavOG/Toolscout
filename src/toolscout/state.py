"""Pending write calls and the audit log, in .toolscout/state.db. Not a cache: keep it."""

import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

EXPIRY_SECONDS = 3600


@contextmanager
def _database(root: Path):
    folder = root / ".toolscout"
    folder.mkdir(exist_ok=True)
    db = sqlite3.connect(folder / "state.db", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, tool_id TEXT, arguments TEXT, "
                       "code TEXT, status TEXT, answer TEXT, created REAL)")
            db.execute("CREATE TABLE IF NOT EXISTS audit (at REAL, event TEXT, tool_id TEXT, call_id TEXT)")
            yield db
    finally:
        db.close()


def audit(root: Path, event: str, tool_id: str, call_id: str = "") -> None:
    """Records what happened, never arguments or results."""
    with _database(root) as db:
        db.execute("INSERT INTO audit VALUES (?, ?, ?, ?)", (time.time(), event, tool_id, call_id))


def history(root: Path, limit: int = 50) -> list[dict]:
    with _database(root) as db:
        rows = db.execute("SELECT * FROM audit ORDER BY rowid DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]


def create(root: Path, tool_id: str, arguments: dict, code: str) -> str:
    call_id = secrets.token_hex(8)
    with _database(root) as db:
        db.execute("INSERT INTO calls VALUES (?, ?, ?, ?, 'pending', NULL, ?)",
                   (call_id, tool_id, json.dumps(arguments), code, time.time()))
    audit(root, "requested", tool_id, call_id)
    return call_id


def get(root: Path, call_id: str) -> dict | None:
    with _database(root) as db:
        row = db.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
    if row is None:
        return None
    call = dict(row)
    if call["status"] == "pending" and time.time() - call["created"] > EXPIRY_SECONDS:
        call["status"] = "expired"
    return call


def pending(root: Path) -> list[dict]:
    with _database(root) as db:
        rows = db.execute("SELECT * FROM calls WHERE status = 'pending' AND created > ? ORDER BY created",
                          (time.time() - EXPIRY_SECONDS,))
        return [dict(row) for row in rows]


def claim(root: Path, call_id: str, status: str) -> bool:
    """Move a pending call on. Only one caller can win, so a call runs at most once."""
    with _database(root) as db:
        changed = db.execute("UPDATE calls SET status = ? WHERE id = ? AND status = 'pending' AND created > ?",
                             (status, call_id, time.time() - EXPIRY_SECONDS))
        return changed.rowcount == 1


def finish(root: Path, call_id: str, status: str, answer) -> None:
    with _database(root) as db:
        db.execute("UPDATE calls SET status = ?, answer = ? WHERE id = ?", (status, json.dumps(answer), call_id))
