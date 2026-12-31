"""Serve the MCP server over HTTP: inside a FastAPI or Starlette app, or on its own."""

import hmac
import inspect
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from anyio import to_thread
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from toolscout import auth, config, runner, state
from toolscout.sdk import Caller, Refused
from toolscout.server import build

log = logging.getLogger(__name__)

MIN_TOKEN_LENGTH = 24
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def mount(app, root: str | Path = ".", path: str | None = None, token_env: str | None = None,
          allowed_origins: tuple[str, ...] | None = None, *, authenticate=None, middleware=(),
          limits_for=None) -> None:
    """Add an MCP route. Refuses to start when the chosen way of checking callers is not set up.

    Arguments left out come from toolscout.toml.
    authenticate(request) -> Caller | str | None: your own login, instead of [auth] mode.
    middleware: functions f(request, proceed), run after any listed in [middleware] use.
    limits_for(caller) -> dict | None: different limits for some callers, instead of [limits] per_caller.
    """
    root = Path(root).resolve()
    settings = config.load(root)["server"]
    check = _access(root, token_env or settings["token_env"], authenticate)
    if token_env:
        runner.PRIVATE_VARIABLES.add(token_env)  # named only here, so the settings cannot hide it
    path = "/" + (settings["path"] if path is None else path).strip("/")
    if path == "/":
        raise ValueError("path cannot be the site root")
    inner = _http_app(root, "/", authenticate is not None, middleware, limits_for)
    origins = settings["allowed_origins"] if allowed_origins is None else allowed_origins
    app.mount(path, _Guard(inner, check, set(origins), _largest_request(root)))

    # The MCP app needs its own startup and shutdown, alongside the host app's.
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(host):
        async with inner.lifespan(inner):
            async with original(host) as value:
                yield value

    app.router.lifespan_context = lifespan


def standalone(root: Path):
    """The guarded app that `toolscout mcp --transport http` serves."""
    settings = config.load(root)["server"]
    check = _access(root, settings["token_env"])
    inner = _http_app(root, "/" + settings["path"].strip("/"))
    return _Guard(inner, check, set(settings["allowed_origins"]), _largest_request(root), health=True)


def serve(root: Path) -> None:
    import uvicorn

    settings = config.load(root)["server"]
    if config.load(root)["auth"]["mode"] == "none" and settings["host"] not in LOCAL_HOSTS:
        raise config.ToolError('[auth] mode = "none" lets anyone in, so the server only listens on this '
                               "computer. Choose another mode to accept other machines.")
    try:
        app = standalone(root)
    except RuntimeError as error:
        raise config.ToolError(str(error)) from None
    if settings["host"] not in LOCAL_HOSTS:
        print("Warning: no TLS here. Put an HTTPS proxy in front before other machines connect.")
    uvicorn.run(app, host=settings["host"], port=settings["port"])


def _http_app(root: Path, path: str, own_login: bool = False, middleware=(), limits_for=None):
    # When callers are told apart, no session is kept: each request stands on its own credentials.
    mode = config.load(root)["auth"]["mode"]
    separate = own_login or mode not in ("none", "shared")
    return build(root, middleware, limits_for).http_app(path=path, stateless_http=True if separate else None)


def _largest_request(root: Path) -> int:
    """In bytes. 0 means no limit."""
    return config.load(root)["limits"]["max_request_kb"] * 1024


def _access(root: Path, token_env: str, authenticate=None):
    """The check of each request: an async function (scope, headers) -> (status, identity or None, message).

    status is 200 to let the request in, 401 to refuse it and 500 when the check itself broke.
    """
    mode = config.load(root)["auth"]["mode"]
    if authenticate is None and ":" in mode:
        authenticate = config.plugin(root, mode)
    if authenticate is not None:
        if not callable(authenticate):
            raise RuntimeError("authenticate must be a function that takes the request")
        return _own_login(authenticate)
    if mode == "none":
        log.warning('[auth] mode = "none": anyone who can reach the server can use it')

        async def anyone(scope, headers):
            return 200, None, ""

        return anyone
    if mode == "shared":
        expected = f"Bearer {_token(token_env)}".encode()

        async def shared(scope, headers):
            allowed = hmac.compare_digest(headers.get(b"authorization", b""), expected)
            return (200 if allowed else 401), None, ""

        return shared
    try:
        auth.secret(root)  # fail now, not on the first request
        if not state.can_revoke(root):
            raise config.ToolError("storage.state needs revoke() and revoked_at() to be used with signed tokens.")
    except config.ToolError as error:
        raise RuntimeError(str(error)) from None

    def verify(header: bytes):
        scheme, _, token = header.decode("latin-1").partition(" ")
        return auth.verify(root, token) if scheme == "Bearer" else None

    async def signed(scope, headers):
        # In a thread: checking for revocation reads the database.
        who = await to_thread.run_sync(verify, headers.get(b"authorization", b""))
        return (200, who, "") if who is not None else (401, None, "")

    return signed


def _own_login(authenticate):
    """Wrap your function: it sees the request's headers, cookies, address and path, never its body."""
    # An object with an async __call__ returns something to await, which is awaited below.
    is_async = inspect.iscoroutinefunction(authenticate)

    async def check(scope, headers):
        request = Request(scope)
        try:
            found = await authenticate(request) if is_async else await to_thread.run_sync(authenticate, request)
            if inspect.isawaitable(found):
                found = await found
        except Refused as error:
            return 401, None, str(error)
        except Exception:  # details go to the server's log, never to the caller
            log.exception("authenticate failed")
            return 500, None, "could not check who is calling"
        caller = _as_caller(found)
        if caller is None:
            return 401, None, ""
        return 200, auth.Identity(caller, "", time.time()), ""

    return check


def _as_caller(found) -> Caller | None:
    """Accept a Caller, a user id, or nothing. Anything else is a mistake, and refused."""
    if isinstance(found, Caller):
        roles = found.roles
        if isinstance(roles, str) or not all(isinstance(role, str) for role in roles):
            log.error("authenticate returned roles that are not a list of names")
            return None
        return found if found.user_id and isinstance(found.user_id, str) else None
    if isinstance(found, str) and found:
        return Caller(found)
    if found not in (None, False, ""):
        log.error("authenticate must return a toolscout.Caller, a user id or None, not %s", type(found).__name__)
    return None


def _token(variable: str) -> str:
    token = os.environ.get(variable, "")
    if len(token) < MIN_TOKEN_LENGTH:
        raise RuntimeError(f"Set {variable} to a random value of at least {MIN_TOKEN_LENGTH} characters.")
    return token


class _Guard:
    def __init__(self, app, check, origins: set[str], largest: int, health: bool = False):
        self.app, self.check, self.origins, self.largest, self.health = app, check, origins, largest, health

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            # For load balancers, which have no credentials. Says only that the process answers.
            if self.health and scope["path"] == "/health" and scope["method"] in ("GET", "HEAD"):
                return await PlainTextResponse("ok")(scope, receive, send)
            headers = dict(scope["headers"])
            origin = headers.get(b"origin")
            # Blocks web pages from reaching the server through the browser.
            if origin is not None and origin.decode("latin-1") not in self.origins:
                return await PlainTextResponse("origin not allowed", 403)(scope, receive, send)
            status, who, message = await self.check(scope, headers)
            if status == 401:
                response = PlainTextResponse(message or "unauthorized", 401, {"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
            if status != 200:
                return await PlainTextResponse(message, status)(scope, receive, send)
            scope = {**scope, auth.SCOPE_KEY: who}
            if self.largest:
                receive = await _within(receive, headers, self.largest)
                if receive is None:
                    return await PlainTextResponse("request too large", 413)(scope, _nothing, send)
        elif scope["type"] != "lifespan":
            return None
        await self.app(scope, receive, send)


async def _within(receive, headers: dict, largest: int):
    """Read the body before the app does. None if it is too big, whatever its headers claim."""
    declared = headers.get(b"content-length", b"0")
    if declared.isdigit() and int(declared) > largest:
        return None
    messages, size = [], 0
    while True:
        message = await receive()
        messages.append(message)
        size += len(message.get("body", b""))
        if size > largest:
            return None
        if message["type"] != "http.request" or not message.get("more_body"):
            break

    async def replay():
        return messages.pop(0) if messages else await receive()

    return replay


async def _nothing():
    return {"type": "http.disconnect"}
