# ToolScout

Turn approved Python functions into agent tools, found by search over one MCP server.

An agent given hundreds of tools gets slower, costlier and more confused, and the OpenAI API refuses more than 128.
ToolScout gives the agent four tools instead: **search, load, call, check a call**. Behind them can be any number
of your own functions, each one approved by a person, run in its own process, and held for approval when it
changes data.

```python
from toolscout import Caller, tool

@tool
def get_order(order_id: str) -> dict:
    """Look up one order by its id."""

@tool(writes=True, roles=["support"], examples=["customer was charged twice"])
def refund_order(order_id: str, caller: Caller) -> dict:
    """Refund a paid order."""
```

## How to explain it

"Agents break down when you hand them hundreds of tools. ToolScout reads your Python code without running it,
lets you approve which functions agents may use, and gives the agent a search tool to find the right one when it
needs it. Anything that changes data waits for a human, and your app's own login decides who may do what."

Measured with `gpt-4o-mini` on real function descriptions ([details](benchmarks/)): at 100 tools, 84% fewer
tokens per task than loading every tool (1,219 against 7,839), and the right tool picked 89% of the time against
76%. At 1,000 tools, with example requests on, the right tool is in the top 5 search results for 98.5% of plainly
worded requests and 66% of vaguely worded ones ([search](docs/SEARCH.md)).

## Try it (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop sync
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop allow orders:get_order orders:list_orders
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop search "look up an order"
.\.venv\Scripts\python.exe -m pytest -q
```

## Documentation

| Guide | For |
|---|---|
| [Set up in your project](docs/SETUP.md) | Install, mark functions, approve, connect an agent |
| [Starter project](examples/starter/README.md) | A working FastAPI app with its own login to copy from |
| [Who may connect, and what they may do](docs/ACCESS.md) | Your own login, API keys, signed tokens, roles, dangerous tools, who approves |
| [Limits and your own checks](docs/LIMITS.md) | Rate, size and concurrency limits, per-caller limits, middleware |
| [Search](docs/SEARCH.md) | How tools are found, example requests, reranking, measured accuracy |
| [Configuration](docs/CONFIGURATION.md) | Every setting in `toolscout.toml`, and what can be given in code |
| [Commands](docs/COMMANDS.md) | Every command |
| [Going to production](docs/PRODUCTION.md) | Checklist: HTTPS, secrets, processes, monitoring, CI |
| [How it works inside](docs/ARCHITECTURE.md) | The request pipeline and what each file does |
| [Security model](SECURITY.md) | What it protects against, and what it does not |
| [Releasing](docs/RELEASING.md) | Building and publishing |

## Three ways to serve it

```python
# 1. Inside your FastAPI or Starlette app, with your own login
import toolscout
toolscout.mount(app, root=".", path="/mcp", authenticate=my_login)

# 2. On a FastMCP server you already have
toolscout.register(mcp, root=".", prefix="shop_")
```

```powershell
# 3. On its own: stdio for a local agent, or HTTP
.\.venv\Scripts\python.exe -m toolscout.cli mcp
.\.venv\Scripts\python.exe -m toolscout.cli mcp --transport http
```

Clients of a mounted route connect to `http://host:port/mcp/` (with the trailing slash).

## What you choose, and what is built in

| | Built in | Or your own |
|---|---|---|
| Who is calling | No login, one shared token, signed tokens (JWT), API keys, a gateway header | `authenticate(request)` function |
| Who may use a tool | `@tool(roles=[...])` | Checks inside the tool using `Caller` |
| Limits | Per minute, per day, at once, request size | Per-caller limits, shared counting (e.g. Redis) |
| Extra checks | | Middleware around every request |
| Search | Keywords, local or OpenAI embeddings, model rerank, example requests | Your embeddings, reranker, search engine or vector database |
| Calls and audit log | SQLite | Your own store (e.g. Postgres) |

## What happens when code changes (run `sync`)

| Change | Result |
|---|---|
| Comments, layout | Nothing |
| Description only | Approval kept, re-indexed |
| Code, parameters, settings, or an imported project file | Back to review |
| Deleted or renamed | Removed |
| File cannot be parsed | Kept but disabled |

`sync --check` writes nothing and fails if the list is out of date (for CI).

## Tools that change data

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> pending
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> approve <call_id> --by <your name>
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> log
```

A tool with a detected change (database or file write, delete, process, network write, shared state, `eval`) waits
for approval even without `writes=True`. The detection reads source code only and errs towards false alarms; list
a false alarm under `[approval] trusted`. `scan` lists functions that could become tools, and `show` prints one's
call tree with what it touches.

## Limits today

- Change detection follows static imports of project files. Dynamic imports, data files and installed libraries
  are not tracked. Write detection is a heuristic, not proof.
- Only top-level functions, with `str`, `int`, `float`, `bool`, `list`, `dict` (optionally `| None`) parameters.
  Wrap class methods in a top-level function.
- Tools are not sandboxed, and no independent security review has been done.

## Test on Linux

`docker build -f Dockerfile.test .` runs the tests and installs the built package.

## Licence

MIT. See [LICENSE](LICENSE).
