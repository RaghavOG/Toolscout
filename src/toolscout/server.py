"""The MCP server. Agents see four tools, however many functions you approve."""

from pathlib import Path

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError as McpToolError
from fastmcp.server.dependencies import get_http_request

from toolscout import auth, config, index, registry, runner
from toolscout.registry import ToolError


def build(root: Path) -> FastMCP:
    settings = config.load(root)["server"]
    mcp = FastMCP(settings["name"], instructions=settings["instructions"] or None)
    register(mcp, root)
    return mcp


def _identity() -> auth.Identity | None:
    """Who sent the request being handled now, as checked by ToolScout's web guard.

    None over stdio, with a shared token, and on a server of your own: tools that need a
    caller or a role are then neither shown nor run.
    """
    try:
        return get_http_request().scope.get(auth.SCOPE_KEY)
    except RuntimeError:  # not an HTTP request
        return None


def register(mcp: FastMCP, root: str | Path = ".", prefix: str = "") -> None:
    """Add the four ToolScout tools to a FastMCP server you already have."""
    root = Path(root).resolve()
    index.warm(root)

    def add(function):
        mcp.tool(name=prefix + function.__name__)(function)
        return function

    @add
    def search_tools(query: str, limit: int = 0) -> list[dict]:
        """Find tools that match a task. Use this before load_tool or call_tool."""
        who = _identity()
        caller = who.caller if who else None
        try:
            return index.search(root, query, limit, lambda entry: registry.may_use(entry, caller))
        except ToolError as error:
            raise McpToolError(str(error)) from None

    @add
    def load_tool(tool_id: str) -> dict:
        """Get the parameters of one tool returned by search_tools."""
        try:
            who = _identity()
            entry = registry.usable(root, tool_id, who.caller if who else None)
        except ToolError as error:
            raise McpToolError(str(error)) from None
        return {"id": tool_id, "description": entry["description"],
                "parameters": entry["parameters"], "writes": entry["writes"]}

    @add
    def call_tool(tool_id: str, arguments: dict) -> dict:
        """Run a tool. Load it first. Tools that change data return a call_id and wait for a person."""
        try:
            return runner.call(root, tool_id, arguments, _identity())
        except ToolError as error:
            raise McpToolError(str(error)) from None

    @add
    def get_call(call_id: str) -> dict:
        """Check a call that was waiting for approval."""
        try:
            return runner.status(root, call_id, _identity())
        except ToolError as error:
            raise McpToolError(str(error)) from None
