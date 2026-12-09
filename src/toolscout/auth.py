"""Signed tokens: who is calling. Only someone holding the secret can make one.

A token is a standard JWT signed with HS256. Its contents (user, roles, expiry, id) can be
read by anyone who has it, so nothing secret goes inside. Changing any of it breaks the
signature. [auth] mode = "signed" switches this on for the HTTP route.
"""

import os
import re
import secrets
import time
from pathlib import Path
from typing import NamedTuple

import jwt

from toolscout import config, state
from toolscout.config import ToolError
from toolscout.sdk import Caller

# Where the web guard puts the checked identity, for the MCP tools to read.
SCOPE_KEY = "toolscout.identity"
MIN_SECRET_LENGTH = 32
MAX_SECONDS = 366 * 24 * 3600
_ALGORITHM = "HS256"
_AUDIENCE = "toolscout"
_ROLE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_UNITS = {"m": 60, "h": 3600, "d": 24 * 3600}


class Identity(NamedTuple):
    """A caller, plus what is needed to check later that the access was not withdrawn."""

    caller: Caller
    token_id: str  # "" when your own login identified the caller
    issued: float


def secret(root: Path) -> str:
    name = config.load(root)["auth"]["secret_env"]
    value = os.environ.get(name, "")
    if len(value) < MIN_SECRET_LENGTH:
        raise ToolError(f"Set {name} to a random value of at least {MIN_SECRET_LENGTH} characters "
                        "(`toolscout token secret` makes one).")
    return value


def new_secret() -> str:
    return secrets.token_urlsafe(48)


def seconds(text: str) -> int:
    """"15m", "12h" or "30d" as seconds."""
    number, unit = text[:-1], text[-1:]
    if not (number.isascii() and number.isdigit() and unit in _UNITS):
        raise ToolError(f'"{text}" is not a length of time. Use for example 15m, 12h or 30d.')
    total = int(number) * _UNITS[unit]
    if not 0 < total <= MAX_SECONDS:
        raise ToolError("A token must last more than nothing and at most 366 days.")
    return total


def issue(root: Path, user: str, roles: list[str], lifetime: int) -> tuple[str, str]:
    """Return (token, token id). The token itself is not stored anywhere."""
    if not (user.strip() == user and 0 < len(user) <= 200 and user.isprintable()):
        raise ToolError("A user must be 1 to 200 printable characters with no spaces at the ends.")
    bad = [role for role in roles if not _ROLE.fullmatch(role)]
    if bad:
        raise ToolError(f"Not usable as role names: {bad}. Use letters, numbers and _ . : -")
    now, token_id = time.time(), secrets.token_hex(8)
    claims = {"sub": user, "roles": sorted(set(roles)), "jti": token_id, "aud": _AUDIENCE,
              "iat": now, "exp": now + lifetime}
    return jwt.encode(claims, secret(root), algorithm=_ALGORITHM), token_id


def verify(root: Path, token: str) -> Identity | None:
    """The identity in a token, or None if it is forged, changed, expired or revoked."""
    key = secret(root)
    try:
        # The algorithm is fixed here, never taken from the token.
        claims = jwt.decode(token, key, algorithms=[_ALGORITHM], audience=_AUDIENCE, leeway=30,
                            options={"require": ["sub", "jti", "aud", "iat", "exp"]})
        user, roles, token_id, issued = claims["sub"], claims.get("roles", []), claims["jti"], float(claims["iat"])
    except (jwt.InvalidTokenError, TypeError, ValueError):
        return None
    if not (isinstance(user, str) and user and isinstance(token_id, str) and isinstance(roles, list)
            and all(isinstance(role, str) for role in roles)):
        return None
    if is_revoked(root, token_id, user, issued):
        return None
    return Identity(Caller(user, tuple(roles)), token_id, issued)


def revoke(root: Path, token_id: str = "", user: str = "") -> None:
    """Withdraw one token, or every token a user holds now. Later tokens for them still work."""
    state.revoke(root, f"token:{token_id}" if token_id else f"user:{user}")


def is_revoked(root: Path, token_id: str, user: str, issued: float) -> bool:
    """With your own login there is no token id; issued is when the request was checked."""
    if token_id and state.revoked_at(root, f"token:{token_id}") is not None:
        return True
    cut_off = state.revoked_at(root, f"user:{user}")
    return cut_off is not None and issued <= cut_off
