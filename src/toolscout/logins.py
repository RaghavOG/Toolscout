"""Ready-made authenticate functions for common setups. Each returns a function for mount(authenticate=...).

Write your own when none fits: it receives the request (headers, cookies, client address, path; not the
body) and returns a toolscout.Caller, a user id, or None to refuse. It may be async. Raise toolscout.Refused
to refuse with a message.
"""

import hashlib
import hmac
import logging

from toolscout.sdk import Caller

log = logging.getLogger(__name__)


def api_keys(keys: dict, header: str = "authorization"):
    """Callers send their own key. keys maps each key to a Caller or a user id.

    Load the keys from your database or secret store, never from source code. Keys are compared by their
    SHA-256 digest in constant time, so a key cannot be guessed one character at a time.
    """
    digests = {}
    for key, who in keys.items():
        if not isinstance(key, str) or len(key) < 24:
            raise ValueError("every API key must be text of at least 24 characters")
        digests[hashlib.sha256(key.encode()).digest()] = who if isinstance(who, Caller) else Caller(str(who))

    def authenticate(request):
        sent = request.headers.get(header, "")
        if header.lower() == "authorization":
            scheme, _, sent = sent.partition(" ")
            if scheme.lower() != "bearer":
                return None
        digest = hashlib.sha256(sent.encode()).digest()
        found = None
        for known, who in digests.items():  # every key is compared, so timing reveals nothing
            if hmac.compare_digest(known, digest):
                found = who
        return found

    return authenticate


def trusted_header(user: str = "x-user-id", roles: str = "", from_addresses: tuple[str, ...] = ("127.0.0.1", "::1")):
    """Your gateway or proxy has already logged the person in and names them in a header.

    Only safe when nothing but that gateway can reach this server: anyone else could send the header
    themselves. Requests from any address not in from_addresses are refused.

    The address is what your web server reports. Never let it take that from X-Forwarded-For sent by anyone
    (uvicorn --forwarded-allow-ips "*"), or a stranger can claim to be the gateway.
    """
    allowed = set(from_addresses)

    def authenticate(request):
        address = request.client.host if request.client else ""
        if address not in allowed:
            log.warning("refused a request from %s: not a trusted gateway", address)
            return None
        user_id = request.headers.get(user, "").strip()
        if not user_id:
            return None
        names = request.headers.get(roles, "") if roles else ""
        return Caller(user_id, tuple(sorted({r.strip() for r in names.split(",") if r.strip()})))

    return authenticate
