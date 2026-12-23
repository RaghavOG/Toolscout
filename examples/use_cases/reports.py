"""Questions about the business, answered from the database. Every tool only reads, so nothing waits."""

import sqlite3
from pathlib import Path

from toolscout import tool

DATABASE = Path(__file__).with_name("sales.db")


def query(sql: str, values: tuple = ()) -> list[dict]:
    # mode=ro: SQLite itself refuses a write, whatever the SQL says.
    db = sqlite3.connect(f"{DATABASE.as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in db.execute(sql, values)]
    finally:
        db.close()


@tool(examples=["how did we do in march", "revenue last month"])
def monthly_sales(month: str) -> dict:
    """Total sales and number of orders in one month, written as 2026-03."""
    return query("SELECT COUNT(*) AS orders, COALESCE(SUM(total), 0) AS sales FROM orders WHERE placed LIKE ?",
                 (f"{month}-%",))[0]


@tool(examples=["who are our best customers"])
def top_customers(limit: int = 5) -> list:
    """Customers who spent the most, highest first."""
    return query("SELECT customer, SUM(total) AS spent FROM orders GROUP BY customer ORDER BY spent DESC LIMIT ?",
                 (min(limit, 50),))
