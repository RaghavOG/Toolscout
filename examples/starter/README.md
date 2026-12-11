# Starter: ToolScout in a real FastAPI app

A small shop with a SQLite database, its own API-key login, members and support staff. Copy this folder's pattern
into your own project.

| File | What it is |
|---|---|
| `db.py` | Your app's database code (tools import it) |
| `setup_db.py` | Creates the demo database and three users |
| `tools/shop.py` | The functions agents may use, marked with `@tool` |
| `login.py` | Your login: who is calling, and per-caller limits |
| `app.py` | Your FastAPI app, with ToolScout mounted at `/mcp` |
| `toolscout.toml` | ToolScout settings |
| `try_it.py` | Calls the server the way an agent would |
| `.env.example` | Copy to `.env` for the OpenAI key |

## Run it (PowerShell)

Use a virtual environment with ToolScout installed. From the `toolscout` folder that is `.\.venv`; in your own
project, install it there:

```powershell
.\.venv\Scripts\python.exe -m pip install -e "C:\path\to\toolscout[fast]" fastapi uvicorn
```

Then, from this folder (`P` is the Python in that environment):

```powershell
$P = "C:\path\to\toolscout\.venv\Scripts\python.exe"
```

```powershell
& $P setup_db.py
```

For vector search and example requests, copy `.env.example` to `.env` and put your OpenAI key in it yourself.
Without a key, delete the `embeddings` and `examples` lines from `toolscout.toml`: search then uses keywords.

Find the tools, then look at what each one touches:

```powershell
& $P -m toolscout.cli sync
```

```powershell
& $P -m toolscout.cli list
```

```powershell
& $P -m toolscout.cli review
```

`review` opens a page in your browser with Approve and Block buttons. Or approve from the command line:

```powershell
& $P -m toolscout.cli allow tools.shop:find_products tools.shop:my_orders tools.shop:get_order tools.shop:refund_order tools.shop:delete_order
```

Check it is ready:

```powershell
& $P -m toolscout.cli check
```

Start the app:

```powershell
& $P -m uvicorn app:app --port 8000
```

In a second terminal, call it as an agent would:

```powershell
& $P try_it.py
```

Expected:

```
Asha searches: ['tools.shop:my_orders', 'tools.shop:find_products', 'tools.shop:get_order']
Asha's orders: {'status': 'done', 'result': [...her two orders...]}
Asha asks for Ravi's order: {'status': 'done', 'result': {'error': 'order not found'}}
Asha tries a refund: Tool not available: tools.shop:refund_order
Meera asks for a refund: {'status': 'pending_approval', 'call_id': '...', ...}
Meera tries to delete over HTTP: Tool not available: tools.shop:delete_order
```

Approve Meera's refund as somebody else (she is user `u9`, so `--by u9` is refused):

```powershell
& $P -m toolscout.cli pending
```

```powershell
& $P -m toolscout.cli approve <call_id> --by your-name
```

```powershell
& $P -m toolscout.cli log
```

If port 8000 is taken, use `--port 8765` and set `$env:STARTER_URL = "http://127.0.0.1:8765/mcp/"` before
`try_it.py`.

## Connect a real agent

**Claude Code**, over HTTP with a user's key, so roles apply:

```powershell
claude mcp add --transport http shop http://127.0.0.1:8000/mcp/ --header "Authorization: Bearer meera-demo-key-000000000000009"
```

**Any MCP client that reads a JSON config** (`.mcp.json` and similar):

```json
{
  "mcpServers": {
    "shop": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp/",
      "headers": { "Authorization": "Bearer meera-demo-key-000000000000009" }
    }
  }
}
```

**Local only (stdio)**: the client starts ToolScout itself. Nobody is identified this way, so only tools without
roles (here `find_products`) are offered:

```json
{
  "mcpServers": {
    "shop": {
      "command": "C:\\path\\to\\toolscout\\.venv\\Scripts\\python.exe",
      "args": ["-m", "toolscout.cli", "--root", "C:\\path\\to\\starter", "mcp"]
    }
  }
}
```

## What each part shows

| In the code | What happens |
|---|---|
| `@tool(roles=["member"])` + `caller: Caller` | Only members see `my_orders`; the agent cannot choose whose orders |
| `get_order` checks `row["user_id"]` | ToolScout cannot know who owns a record, so the tool checks |
| `refund_order` runs an `UPDATE` | Detected as a database write: every call waits for a person |
| `@tool(dangerous=True)` on `delete_order` | Not offered over HTTP at all |
| `examples=[...]` | Helps search match "where is my order" |
| `[auth] mode = "login:authenticate"` | Your own users table decides who is calling |
| `[limits] per_caller` | Support staff get 300 requests a minute, members 60 |
| `approver_must_differ = true` | Nobody approves their own refund |

## Doing the same in your project

1. Install ToolScout into your project's environment.
2. Put `@tool` on the functions agents should use, with type hints and a one-line docstring.
3. Write `login.py` around your existing login (session cookie, JWT, API keys). See [access](../../docs/guides/own-login.md).
4. Copy `toolscout.toml` and adjust it.
5. `sync`, `review`, `check`, then `toolscout.mount(app)` in your app.
6. Commit `toolscout.toml` and `toolscout.tools.json`; ignore `.toolscout/` and `.env`.

Before others use it: [going to production](../../docs/guides/production.md).
