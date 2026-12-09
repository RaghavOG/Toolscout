"""The functions agents may use. Nothing here is exposed until you sync and approve it."""

from db import connect

from toolscout import Caller, tool


@tool(examples=["is the blender in stock", "how much does a kettle cost"])
def find_products(text: str) -> list:
    """Search products by name, with price and how many are in stock."""
    with connect() as db:
        rows = db.execute("SELECT name, price, stock FROM products WHERE name LIKE ?", (f"%{text}%",))
        return [dict(row) for row in rows]


@tool(roles=["member"], examples=["where is my order", "what did I buy"])
def my_orders(caller: Caller) -> list:
    """List the orders of whoever is asking."""
    with connect() as db:
        rows = db.execute("SELECT id, product, total, status FROM orders WHERE user_id = ?", (caller.user_id,))
        return [dict(row) for row in rows]


@tool(roles=["member", "support"])
def get_order(order_id: str, caller: Caller) -> dict:
    """Look up one order by its id. Members see only their own orders."""
    with connect() as db:
        row = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    # ToolScout cannot know who owns a record: the tool checks it.
    if row is None or (not caller.has_role("support") and row["user_id"] != caller.user_id):
        return {"error": "order not found"}
    return dict(row)


@tool(roles=["support"], examples=["customer was charged twice", "give the money back for order 1003"])
def refund_order(order_id: str, caller: Caller) -> dict:
    """Refund a paid order. Waits for a person to approve it."""
    with connect() as db:
        changed = db.execute("UPDATE orders SET status = 'refunded' WHERE id = ? AND status = 'paid'", (order_id,))
    return {"order": order_id, "refunded": changed.rowcount == 1, "by": caller.user_id}


@tool(roles=["support"], dangerous=True)
def delete_order(order_id: str) -> dict:
    """Delete an order permanently."""
    with connect() as db:
        db.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    return {"deleted": order_id}
