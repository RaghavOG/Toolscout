"""Serve the MCP server over HTTP: inside a FastAPI or Starlette app, or on its own."""

import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path

from anyio import to_thread
from starlette.responses import PlainTextResponse

from toolscout import auth, config, state
from toolscout.server import build

MIN_TOKEN_LENGTH = 24


def mount(app, root: str | Path = ".", path: str | None = None, token_env: str | None = None,
          allowed_origins: tuple[str, ...] | None = None) -> None:
    """Add an MCP route. Refuses to start without a strong token or signing secret.

    Arguments left out come from [server] in toolscout.toml. With [auth] mode = "shared" one
    token lets in everyone and identifies nobody; "signed" gives each user their own.
    """
    root = Path(root).resolve()
    settings = config.load(root)["server"]
    check = _access(root, token_env or settings["token_env"])
    path = "/" + (settings["path"] if path is None else path).strip("/")
    if path == "/":
        raise ValueError("path cannot be the site root")
    inner = _http_app(root, "/")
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
    return _Guard(inner, check, set(settings["allowed_origins"]), _largest_request(root))


def serve(root: Path) -> None:
    import uvicorn

    settings = config.load(root)["server"]
    try:
        app = standalone(root)
    except RuntimeError as error:
        raise config.ToolError(str(error)) from None
    if settings["host"] not in ("127.0.0.1", "localhost", "::1"):
        print("Warning: no TLS here. Put an HTTPS proxy in front before other machines connect.")
    uvicorn.run(app, host=settings["host"], port=settings["port"])


def _http_app(root: Path, path: str):
    # With signed tokens no session is kept, so each request stands on its own token.
    signed = config.load(root)["auth"]["mode"] == "signed"
    return build(root).http_app(path=path, stateless_http=True if signed else None)


def _largest_request(root: Path) -> int:
    """In bytes. 0 means no limit."""
    return config.load(root)["limits"]["max_request_kb"] * 1024


def _access(root: Path, token_env: str):
    """A check of the Authorization header: returns (let in?, identity or None)."""
    if config.load(root)["auth"]["mode"] == "shared":
        expected = f"Bearer {_token(token_env)}".encode()
        return lambda header: (hmac.compare_digest(header, expected), None)
    try:
        auth.secret(root)  # fail now, not on the first request
        if not state.can_revoke(root):
            raise config.ToolError("storage.state needs revoke() and revoked_at() to be used with signed tokens.")
    except config.ToolError as error:
        raise RuntimeError(str(error)) from None

    def signed(header: bytes):
        scheme, _, token = header.decode("latin-1").partition(" ")
        who = auth.verify(root, token) if scheme == "Bearer" else None
        return who is not None, who

    return signed


def _token(variable: str) -> str:
    token = os.environ.get(variable, "")
    if len(token) < MIN_TOKEN_LENGTH:
        raise RuntimeError(f"Set {variable} to a random value of at least {MIN_TOKEN_LENGTH} characters.")
    return token


class _Guard:
    def __init__(self, app, check, origins: set[str], largest: int):
        self.app, self.check, self.origins, self.largest = app, check, origins, largest

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            origin = headers.get(b"origin")
            # Blocks web pages from reaching the server through the browser.
            if origin is not None and origin.decode("latin-1") not in self.origins:
                return await PlainTextResponse("origin not allowed", 403)(scope, receive, send)
            # In a thread: checking for revocation reads the database.
            allowed, who = await to_thread.run_sync(self.check, headers.get(b"authorization", b""))
            if not allowed:
                response = PlainTextResponse("unauthorized", 401, {"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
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
