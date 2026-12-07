"""Serve the MCP server from inside a FastAPI or Starlette app."""

import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.responses import PlainTextResponse

from toolscout.server import build

MIN_TOKEN_LENGTH = 24


def mount(app, root: str | Path = ".", path: str = "/mcp", token_env: str = "TOOLSCOUT_TOKEN",
          allowed_origins: tuple[str, ...] = ()) -> None:
    """Add an MCP route at `path`. Refuses to start without a strong token.

    One shared token: it does not identify individual users.
    """
    token = os.environ.get(token_env, "")
    if len(token) < MIN_TOKEN_LENGTH:
        raise RuntimeError(f"Set {token_env} to a random value of at least {MIN_TOKEN_LENGTH} characters.")
    path = "/" + path.strip("/")
    if path == "/":
        raise ValueError("path cannot be the site root")
    inner = build(Path(root).resolve()).http_app(path="/")
    app.mount(path, _Guard(inner, token, set(allowed_origins)))

    # The MCP app needs its own startup and shutdown, alongside the host app's.
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(host):
        async with inner.lifespan(inner):
            async with original(host) as value:
                yield value

    app.router.lifespan_context = lifespan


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
