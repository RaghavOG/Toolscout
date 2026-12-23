"""Makes the demo database the examples read. Run it once: python setup_db.py"""

import sqlite3
from pathlib import Path

ORDERS = [(1, "asha", 450.0, "2026-03-02"), (2, "ben", 120.0, "2026-03-14"), (3, "asha", 80.0, "2026-04-01")]


def main() -> None:
    db = sqlite3.connect(Path(__file__).with_name("sales.db"))
    with db:
        db.execute("DROP TABLE IF EXISTS orders")
        db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT, total REAL, placed TEXT)")
        db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", ORDERS)
    db.close()


if __name__ == "__main__":
    main()
