"""The MCP server. Agents see four tools, however many functions you approve."""

import copy
from contextlib import nullcontext
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError as McpToolError
from fastmcp.server.dependencies import get_http_request

from toolscout import auth, config, index, limits, registry, runner
from toolscout import middleware as _middleware
from toolscout.registry import ToolError
from toolscout.sdk import ToolRequest


def build(root: str | Path = ".", middleware_functions=(), limits_for=None) -> FastMCP:
    """A complete ToolScout MCP server for one project, as `toolscout mcp` serves it."""
    root = Path(root).resolve()
    settings = config.load(root)["server"]
    mcp = FastMCP(settings["name"], instructions=settings["instructions"] or INSTRUCTIONS)
    register(mcp, root, middleware=middleware_functions, limits_for=limits_for)
    return mcp


INSTRUCTIONS = (
    "These tools act on this application's data. When a request could be answered or done by a tool, use one "
    "instead of explaining how the user could do it: call search_tools with a short description of the task, "
    "then call_tool with the best match. If nothing fits, search again with other words before saying no tool "
    "exists. Calls that change data wait for a person to approve them; tell the user the call_id.")


def _request() -> tuple[bool, auth.Identity | None, bool]:
    """(did it pass ToolScout's web guard?, who the guard found it to be, did it come over HTTP?)

    The identity is None over stdio, with a shared token, and on a server of your own: tools that
    need a caller or a role are then neither shown nor run.
    """
    try:
        scope = get_http_request().scope
    except RuntimeError:  # not an HTTP request
        return False, None, False
    return auth.SCOPE_KEY in scope, scope.get(auth.SCOPE_KEY), True


def register(mcp: FastMCP, root: str | Path = ".", prefix: str = "", *, middleware=(), limits_for=None) -> None:
    """Add the four ToolScout tools to a FastMCP server you already have.

    middleware: functions f(request, proceed), run after any listed in [middleware] use.
    limits_for(caller) -> dict | None: different limits for some callers, instead of [limits] per_caller.
    """
    root = Path(root).resolve()
    checks = _middleware.load(root) + _middleware.check_all(list(middleware))
    limiter = limits.Limiter(root, limits_for)
    index.warm(root)

    def handle(action: str, run, **details):
        """Every request: who is it, is it within the limits, your checks, then the request."""
        guarded, who, remote = _request()
        caller = who.caller if who else None
        try:
            # Limits belong to ToolScout's HTTP route; a local connection is not limited.
            if guarded:
                limiter.count(caller)
            place = limiter.one_call(caller) if guarded and action == "call" else nullcontext()
            with place:
                return _middleware.run(checks, ToolRequest(action, caller, **details), lambda: run(who, caller, remote))
        except ToolError as error:
            raise McpToolError(str(error)) from None

    def add(function):
        mcp.tool(name=prefix + function.__name__)(function)
        return function

    @add
    def search_tools(query: str, limit: int = 0) -> list[dict]:
        """Find tools for a task. Describe what the user wants done in a few words.

        Returns the best matches with their parameters, so you can call one with call_tool straight away.
        If none fits, search again with different words.
        """
        def find(who, caller, remote):
            def allow(entry):
                return registry.may_use(entry, caller) and registry.reachable(root, entry["id"], entry, remote)

            return index.search(root, query, limit, allow, parameters=True)

        return handle("search", find, query=query)

    @add
    def load_tool(tool_id: str) -> dict:
        """Get the full description and parameters of one tool returned by search_tools."""

        def load(who, caller, remote):
            entry = registry.usable(root, tool_id, caller, remote)
            return {"id": tool_id, "description": entry["description"],
                    "parameters": entry["parameters"], "writes": entry["writes"]}

        return handle("load", load, tool_id=tool_id)

    @add
    def call_tool(tool_id: str, arguments: dict) -> dict:
        """Run a tool found with search_tools. Tools that change data return a call_id and wait for a person."""
        # Middleware gets a copy, so what runs is what the agent sent.
        return handle("call", lambda who, caller, remote: runner.call(root, tool_id, arguments, who, remote),
                      tool_id=tool_id, arguments=copy.deepcopy(arguments))

    @add
    def get_call(call_id: str) -> dict:
        """Check a call that was waiting for approval."""
        return handle("status", lambda who, caller, remote: runner.status(root, call_id, who), call_id=call_id)
