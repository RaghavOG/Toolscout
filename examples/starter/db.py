"""Your app's own database code. Tools import it like any other module."""

import os
import sqlite3
from pathlib import Path

DATABASE = os.environ.get("STARTER_DATABASE", str(Path(__file__).with_name("shop.db")))


def connect() -> sqlite3.Connection:
    """Each tool call runs in a fresh process, so every tool opens its own connection."""
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    return db
