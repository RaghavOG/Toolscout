"""Serve the MCP server over HTTP: inside a FastAPI or Starlette app, or on its own."""

import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.responses import PlainTextResponse

from toolscout import config
from toolscout.server import build

MIN_TOKEN_LENGTH = 24


def mount(app, root: str | Path = ".", path: str | None = None, token_env: str | None = None,
          allowed_origins: tuple[str, ...] | None = None) -> None:
    """Add an MCP route. Refuses to start without a strong token.

    Arguments left out come from [server] in toolscout.toml.
    One shared token: it does not identify individual users.
    """
    root = Path(root).resolve()
    settings = config.load(root)["server"]
    token = _token(token_env or settings["token_env"])
    path = "/" + (settings["path"] if path is None else path).strip("/")
    if path == "/":
        raise ValueError("path cannot be the site root")
    inner = build(root).http_app(path="/")
    origins = settings["allowed_origins"] if allowed_origins is None else allowed_origins
    app.mount(path, _Guard(inner, token, set(origins)))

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
    token = _token(settings["token_env"])
    inner = build(root).http_app(path="/" + settings["path"].strip("/"))
    return _Guard(inner, token, set(settings["allowed_origins"]))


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


def _token(variable: str) -> str:
    token = os.environ.get(variable, "")
    if len(token) < MIN_TOKEN_LENGTH:
        raise RuntimeError(f"Set {variable} to a random value of at least {MIN_TOKEN_LENGTH} characters.")
    return token


class _Guard:
    def __init__(self, app, token: str, origins: set[str]):
        self.app, self.expected, self.origins = app, f"Bearer {token}".encode(), origins

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            origin = headers.get(b"origin")
            # Blocks web pages from reaching the server through the browser.
            if origin is not None and origin.decode("latin-1") not in self.origins:
                return await PlainTextResponse("origin not allowed", 403)(scope, receive, send)
            if not hmac.compare_digest(headers.get(b"authorization", b""), self.expected):
                response = PlainTextResponse("unauthorized", 401, {"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
        elif scope["type"] != "lifespan":
            return None
        await self.app(scope, receive, send)
