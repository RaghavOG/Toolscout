"""Your login, named in toolscout.toml: [auth] mode = "login:authenticate".

Here callers send an API key, looked up in your own users table. Replace the body with your session cookie,
JWT from your identity provider, or whatever your app already uses.
"""

import hashlib

from db import connect

from toolscout import Caller


def authenticate(request) -> Caller | None:
    """Return who is calling, or None to refuse (HTTP 401)."""
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not key:
        return None
    with connect() as db:
        user = db.execute("SELECT id, role FROM users WHERE key_hash = ?",
                          (hashlib.sha256(key.encode()).hexdigest(),)).fetchone()
    return Caller(user["id"], (user["role"],)) if user else None


def limits_for(caller: Caller | None) -> dict | None:
    """Support staff get more requests a minute than members. None keeps [limits]."""
    return {"calls_per_minute": 300} if caller and caller.has_role("support") else None
