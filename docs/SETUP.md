# Using ToolScout in your project

Needs Python 3.12 or newer. It is not on PyPI yet, so install it from its folder.

## 1. Install into your project's virtual environment

```powershell
cd C:\path\to\your\project
```

```powershell
.\.venv\Scripts\python.exe -m pip install -e "C:\path\to\toolscout"
```

With vector search and a few hundred tools or more, add `[fast]` after the folder path
(`"C:\path\to\toolscout[fast]"`) to get [numpy](CONFIGURATION.md#faster-vector-search-numpy-optional).

Use the project's environment so your functions can import their own libraries. If ToolScout runs from a
different environment, set `[run] python` to the project's interpreter and install ToolScout there too.

## 2. Mark functions

```python
from toolscout import tool

@tool
def get_order(order_id: str) -> dict:
    """Look up one order by its id."""

@tool(writes=True)
def refund_order(order_id: str, amount: float | None = None) -> dict:
    """Refund a paid order."""
```

A tool must be a top-level function. Parameters need type hints: `str`, `int`, `float`, `bool`, `list`,
`dict`, optionally `| None`. The return value must be JSON-serialisable. Search relies on the docstring.
Wrap a class method in a top-level function. Each call runs in a fresh process, so the function must open
its own database connection.

If your connection helper also creates tables, every tool that uses it counts as a write and waits for
approval. Create tables in a separate setup step.

## 3. Sync and approve

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli sync
```

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli review
```

## 4. Connect an agent

For an MCP client that starts servers itself (use full paths):

```json
{
  "mcpServers": {
    "toolscout": {
      "command": "C:\\path\\to\\project\\.venv\\Scripts\\python.exe",
      "args": ["-m", "toolscout.cli", "--root", "C:\\path\\to\\project", "mcp"]
    }
  }
}
```

Or inside a FastAPI app: `toolscout.mount(app, root=".")`.
Or on a FastMCP server you already have: `toolscout.register(mcp, root=".", prefix="shop_")`.

For separate users and roles over HTTP, see [access](ACCESS.md).

## 5. Git

Commit `toolscout.toml` and `toolscout.tools.json`. Ignore `.toolscout/` and `.env`.
