# ToolScout (week 1)

Turn approved Python functions into agent tools, found by search over one MCP server.

## Try it (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop sync
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop allow orders:get_order orders:list_orders
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop search "look up an order"
.\.venv\Scripts\python.exe -m pytest -q
```

## How a call flows

| File | Job |
|---|---|
| `sdk.py` | `@tool` labels a function |
| `scanner.py` | Reads source code (without running it) and builds each parameter schema |
| `registry.py` | `toolscout.tools.json`: approval, change detection, search |
| `server.py` | MCP server with `search_tools`, `load_tool`, `call_tool` |
| `runner.py` | Checks approval, code hash and arguments |
| `worker.py` | Runs the function in a separate process |

## Limits today

- Search is plain word matching; keyword + vector search is week 2.
- Any edit to a tool's file sends it back to review. Edits in *other* files it imports are not detected yet.
- `writes=True` tools cannot be called; per-call approval is week 5.
- The tool does not detect writes itself: it trusts the `writes` label until week 4.
- The worker process is not a security sandbox. An agent with shell or file access can edit the tool list.
- Only top-level functions with `str`, `int`, `float`, `bool`, `list`, `dict` (optionally `| None`) parameters.
