# Connect an agent

ToolScout is an ordinary [MCP](https://modelcontextprotocol.io) server, so any MCP client can use it. There are two
ways to connect.

| | stdio | HTTP |
|---|---|---|
| Who starts the server | The client, as a child process | You (`mount()` in your app, or `toolscout mcp --transport http`) |
| Who is calling | Nobody is identified: it is you, on your computer | Your login decides |
| Tools with `roles` or a `Caller` | Not offered | Offered by role |
| Limits | None | Per caller |
| Use for | Your own agent on your own machine | Everyone else |

`toolscout connect` prints the stdio settings below with your own paths filled in.

## Claude Code

=== "HTTP"

    ```powershell
    claude mcp add --transport http shop http://127.0.0.1:8000/mcp/ --header "Authorization: Bearer <your key>"
    ```

=== "stdio"

    ```powershell
    claude mcp add shop -- C:\path\to\project\.venv\Scripts\python.exe -m toolscout.cli --root C:\path\to\project mcp
    ```

Then ask Claude to do something your tools can do; it will search, then call.

## A JSON config (Claude Desktop, Cursor, `.mcp.json` and others)

=== "HTTP"

    ```json
    {
      "mcpServers": {
        "shop": {
          "type": "http",
          "url": "http://127.0.0.1:8000/mcp/",
          "headers": { "Authorization": "Bearer <your key>" }
        }
      }
    }
    ```

=== "stdio"

    ```json
    {
      "mcpServers": {
        "shop": {
          "command": "C:\\path\\to\\project\\.venv\\Scripts\\python.exe",
          "args": ["-m", "toolscout.cli", "--root", "C:\\path\\to\\project", "mcp"]
        }
      }
    }
    ```

Field names for HTTP servers differ slightly between clients; check your client's documentation. Use full paths for
stdio: clients do not start in your project folder.

!!! warning "Keep the trailing slash"
    A route mounted with `toolscout.mount()` is served at `/mcp/`, with the slash.

## From your own Python code

```python
import asyncio

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport


async def main():
    server = StreamableHttpTransport("http://127.0.0.1:8000/mcp/", auth="<your key>")
    async with Client(server) as client:
        print(await client.list_tools())                     # the four ToolScout tools
        found = await client.call_tool("search_tools", {"query": "refund an order"})
        print(found.data)


asyncio.run(main())
```

To hand the tools to a model yourself, pass `client.list_tools()` to it as function definitions and forward its tool
calls to `client.call_tool`, as the [benchmark agent](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/real/product_vague.py)
does.

## What the agent sees

Four tools, and instructions:

| Tool | Does |
|---|---|
| `search_tools(query, limit)` | Finds approved tools this caller may use, with their parameters |
| `load_tool(tool_id)` | Full description and parameters of one tool (optional) |
| `call_tool(tool_id, arguments)` | Runs a read, or queues a write and returns a `call_id` |
| `get_call(call_id)` | Status and result of a queued call |

The server's instructions tell the model to use a tool rather than explain how the user could do it. Replace them
with `[server] instructions`. Details: [MCP tools reference](../reference/mcp-tools.md).
