"""A tiny sample app with in-memory data."""

from toolscout import tool

ORDERS = {"1001": {"status": "paid", "total": 450.0}, "1002": {"status": "shipped", "total": 120.0}}


@tool
def get_order(order_id: str) -> dict:
    """Look up one order by its id."""
    return ORDERS.get(order_id, {"error": "order not found"})


@tool
def list_orders(status: str | None = None) -> list:
    """List order ids, optionally filtered by status."""
    return [i for i, order in ORDERS.items() if status in (None, order["status"])]


@tool(writes=True)
def refund_order(order_id: str, amount: float | None = None) -> dict:
    """Refund a paid order, fully or partly."""
    return {"refunded": order_id, "amount": amount}
