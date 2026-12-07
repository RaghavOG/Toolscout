# ToolScout (week 2)

Turn approved Python functions into agent tools, found by search over one MCP server.

## Try it (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop sync
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop allow orders:get_order orders:list_orders
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop search "look up an order"
.\.venv\Scripts\python.exe -m pytest -q
```

## Vector search (optional)

Create `toolscout.toml` in the project folder with one of:

```toml
embeddings = "openai"   # sends tool names, descriptions, parameter names and queries to OpenAI
embeddings = "local"    # needs: pip install "toolscout[local]", downloads a model on first use
```

For OpenAI, put `OPENAI_API_KEY=...` in `.env` yourself. Without vectors, search uses keywords only.

## What happens when code changes (run `sync`)

| Change | Result |
|---|---|
| Comments, layout | Nothing |
| Description only | Approval kept, re-indexed |
| Code, parameters, or an imported project file | Back to review |
| Deleted or renamed | Removed |
| File cannot be parsed | Kept but disabled |

`sync --check` writes nothing and fails if the list is out of date (for CI).

## How a call flows

| File | Job |
|---|---|
| `sdk.py` | `@tool` labels a function |
| `scanner.py` | Reads source code (without running it) and builds each parameter schema |
| `registry.py` | `toolscout.tools.json`: approval and change detection |
| `index.py` | Vector search when switched on, BM25 keywords otherwise |
| `embeddings.py` | Local or OpenAI embeddings, off by default |
| `server.py` | MCP server with `search_tools`, `load_tool`, `call_tool` |
| `runner.py` | Checks approval, code hash and arguments |
| `worker.py` | Runs the function in a separate process |

## Limits today

- Search quality is modest: see `benchmarks/results_v2.md`. Adding example requests to docstrings helps.
- Change detection follows static imports of project files. Dynamic imports, data files and installed libraries are not tracked.
- `writes=True` tools cannot be called; per-call approval is week 5.
- The tool does not detect writes itself: it trusts the `writes` label until week 4.
- The worker process is not a security sandbox. An agent with shell or file access can edit the tool list.
- Only top-level functions with `str`, `int`, `float`, `bool`, `list`, `dict` (optionally `| None`) parameters.
