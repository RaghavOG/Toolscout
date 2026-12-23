"""An assistant inside your product, where each customer may touch only their own data."""

import sqlite3
from pathlib import Path

from toolscout import Caller, tool

DATABASE = Path(__file__).with_name("sales.db")


@tool(examples=["what have I bought"])
def my_orders(caller: Caller) -> list:
    """List the orders of whoever is asking."""
    db = sqlite3.connect(DATABASE)
    try:
        rows = db.execute("SELECT id, total, placed FROM orders WHERE customer = ?", (caller.user_id,))
        return [{"id": i, "total": total, "placed": placed} for i, total, placed in rows]
    finally:
        db.close()


@tool(examples=["I ordered this by mistake"])
def cancel_my_order(order_id: int, caller: Caller) -> dict:
    """Cancel one of the caller's own orders."""
    db = sqlite3.connect(DATABASE)
    try:
        with db:
            # The owner is part of the WHERE: someone else's order number changes nothing.
            changed = db.execute("DELETE FROM orders WHERE id = ? AND customer = ?", (order_id, caller.user_id))
        return {"order": order_id, "cancelled": changed.rowcount == 1}
    finally:
        db.close()
