"""The MCP server. Agents see four tools, however many functions you approve."""

import copy
from contextlib import nullcontext
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError as McpToolError
from fastmcp.server.dependencies import get_http_request

from toolscout import auth, config, index, limits, middleware, registry, runner
from toolscout.registry import ToolError
from toolscout.sdk import ToolRequest


def build(root: Path) -> FastMCP:
    settings = config.load(root)["server"]
    mcp = FastMCP(settings["name"], instructions=settings["instructions"] or None)
    register(mcp, root)
    return mcp


def _guarded() -> tuple[bool, auth.Identity | None]:
    """(did this request come through ToolScout's web guard?, who the guard found it to be)

    The identity is None over stdio, with a shared token, and on a server of your own: tools that
    need a caller or a role are then neither shown nor run.
    """
    try:
        scope = get_http_request().scope
    except RuntimeError:  # not an HTTP request
        return False, None
    return auth.SCOPE_KEY in scope, scope.get(auth.SCOPE_KEY)


def register(mcp: FastMCP, root: str | Path = ".", prefix: str = "") -> None:
    """Add the four ToolScout tools to a FastMCP server you already have."""
    root = Path(root).resolve()
    checks = middleware.load(root)
    limiter = limits.Limiter(root)
    index.warm(root)

    def handle(action: str, run, **details):
        """Every request: who is it, is it within the limits, your checks, then the request."""
        guarded, who = _guarded()
        caller = who.caller if who else None
        user = caller.user_id if caller else ""
        try:
            # Limits belong to ToolScout's HTTP route; a local connection is not limited.
            if guarded:
                limiter.count(user)
            place = limiter.one_call(user) if guarded and action == "call" else nullcontext()
            with place:
                return middleware.run(checks, ToolRequest(action, caller, **details), lambda: run(who, caller))
        except ToolError as error:
            raise McpToolError(str(error)) from None

    def add(function):
        mcp.tool(name=prefix + function.__name__)(function)
        return function

    @add
    def search_tools(query: str, limit: int = 0) -> list[dict]:
        """Find tools that match a task. Use this before load_tool or call_tool."""
        return handle("search", lambda who, caller: index.search(
            root, query, limit, lambda entry: registry.may_use(entry, caller)), query=query)

    @add
    def load_tool(tool_id: str) -> dict:
        """Get the parameters of one tool returned by search_tools."""

        def load(who, caller):
            entry = registry.usable(root, tool_id, caller)
            return {"id": tool_id, "description": entry["description"],
                    "parameters": entry["parameters"], "writes": entry["writes"]}

        return handle("load", load, tool_id=tool_id)

    @add
    def call_tool(tool_id: str, arguments: dict) -> dict:
        """Run a tool. Load it first. Tools that change data return a call_id and wait for a person."""
        # Middleware gets a copy, so what runs is what the agent sent.
        return handle("call", lambda who, caller: runner.call(root, tool_id, arguments, who),
                      tool_id=tool_id, arguments=copy.deepcopy(arguments))

    @add
    def get_call(call_id: str) -> dict:
        """Check a call that was waiting for approval."""
        return handle("status", lambda who, caller: runner.status(root, call_id, who), call_id=call_id)
