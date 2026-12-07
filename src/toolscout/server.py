"""The MCP server. Agents see four tools, however many functions you approve."""

from pathlib import Path

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError as McpToolError

from toolscout import index, registry, runner
from toolscout.registry import ToolError


def build(root: Path) -> FastMCP:
    mcp = FastMCP("toolscout")

    @mcp.tool
    def search_tools(query: str, limit: int = 5) -> list[dict]:
        """Find tools that match a task. Use this before load_tool or call_tool."""
        return index.search(root, query, limit)

    @mcp.tool
    def load_tool(tool_id: str) -> dict:
        """Get the parameters of one tool returned by search_tools."""
        try:
            entry = registry.approved(root, tool_id)
        except ToolError as error:
            raise McpToolError(str(error)) from None
        return {"id": tool_id, "description": entry["description"],
                "parameters": entry["parameters"], "writes": entry["writes"]}

    @mcp.tool
    def call_tool(tool_id: str, arguments: dict) -> dict:
        """Run a tool. Load it first. Tools that change data return a call_id and wait for a person."""
        try:
            return runner.call(root, tool_id, arguments)
        except ToolError as error:
            raise McpToolError(str(error)) from None

    @mcp.tool
    def get_call(call_id: str) -> dict:
        """Check a call that was waiting for approval."""
        try:
            return runner.status(root, call_id)
        except ToolError as error:
            raise McpToolError(str(error)) from None

    return mcp
