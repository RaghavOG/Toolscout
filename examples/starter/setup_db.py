"""Create a small SQLite database for the starter. Run once: python setup_db.py

Kept apart from the tools: a tool that creates tables would count as a write and wait for approval.
"""

import hashlib
import sqlite3

from db import DATABASE

# Demo API keys. In a real app each user gets a random key and only its hash is stored.
USERS = [
    ("u1", "Asha", "member", "asha-demo-key-0000000000000001"),
    ("u2", "Ravi", "member", "ravi-demo-key-0000000000000002"),
    ("u9", "Meera", "support", "meera-demo-key-000000000000009"),
]

with sqlite3.connect(DATABASE) as db:
    db.executescript("""
        DROP TABLE IF EXISTS users; DROP TABLE IF EXISTS orders; DROP TABLE IF EXISTS products;
        CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT, role TEXT, key_hash TEXT UNIQUE);
        CREATE TABLE orders (id TEXT PRIMARY KEY, user_id TEXT, product TEXT, total REAL, status TEXT);
        CREATE TABLE products (name TEXT, price REAL, stock INTEGER);
    """)
    db.executemany("INSERT INTO users VALUES (?, ?, ?, ?)",
                   [(i, n, r, hashlib.sha256(k.encode()).hexdigest()) for i, n, r, k in USERS])
    db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", [
        ("1001", "u1", "kettle", 45.0, "paid"), ("1002", "u1", "toaster", 30.0, "shipped"),
        ("1003", "u2", "blender", 80.0, "paid")])
    db.executemany("INSERT INTO products VALUES (?, ?, ?)",
                   [("kettle", 45.0, 12), ("toaster", 30.0, 0), ("blender", 80.0, 4)])
print(f"created {DATABASE}")
