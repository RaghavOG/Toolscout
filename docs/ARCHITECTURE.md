# How it works inside

## The idea

Agents get worse and more expensive as you give them more tools: every tool definition is sent with every request,
and similar tools confuse the model. The OpenAI API refuses more than 128.

ToolScout gives the agent **four** tools instead, whatever the number of functions behind them:

| MCP tool | Does |
|---|---|
| `search_tools(query)` | Finds the approved tools that fit a task, with their parameters |
| `load_tool(tool_id)` | Full description and parameters of one (optional) |
| `call_tool(tool_id, arguments)` | Runs it, or queues it for a person if it changes data |
| `get_call(call_id)` | Status and result of a queued call |

## Life of a tool

```
@tool in your code ──sync──▶ toolscout.tools.json (pending) ──review/allow──▶ approved ──▶ searchable
        │                          ▲
        └── code changes ── sync ──┘  (back to pending; description-only changes keep approval)
```

`sync` reads your source code with Python's `ast` module. Nothing is imported or run. It builds each tool's
parameter schema from type hints, follows the call tree through your project to detect effects (database and file
writes, deletes, processes, network, `eval`) and records a hash of the code and of every project file it imports.

## Life of a request (HTTP)

```
request ─▶ origin check ─▶ who is calling? ─▶ size limit ─▶ rate limit ─▶ your middleware ─▶ ToolScout's checks ─▶ run ─▶ audit log
            (403)          (your login,       (413)         (per user)     (may refuse)        approved? unchanged?
                            token: 401)                                                        role? dangerous?
                                                                                               arguments? writes wait
```

Over stdio the first four steps are skipped: the agent runs on your computer as you.

## Search

```
query ─▶ vector of the query ─▶ compare with each tool's description and example requests ─▶ top 50
           (cached by wording)     (numpy if installed)                                       │
                                                                                               ▼
                       keywords (BM25) if vectors are off or fail ◀── optional model rerank of the top 20 ─▶ top 5
```

A tool's score is the average of how well the request matches its description and how well it matches its best
example request. See [search](SEARCH.md).

## Running a tool

Each call runs in a new Python process (`toolscout.worker`) with a time limit, the project's interpreter and your
environment minus ToolScout's secrets. The worker checks the code hash again, fills in the `Caller` parameter if
the tool has one, and returns JSON. A tool that changes data is stored as a pending call and runs only when a
person approves it, once.

## Files

| File | Job |
|---|---|
| `config.py` | Reads and checks `toolscout.toml` |
| `sdk.py` | `@tool`, `Caller`, `Refused`, `ToolRequest`: what your code imports |
| `scanner.py` | Reads source code (without running it) and builds each parameter schema |
| `effects.py` | Call tree and detected effects |
| `registry.py` | `toolscout.tools.json`: approval, change detection, roles, dangerous tools |
| `index.py` | Vector search when switched on, BM25 keywords otherwise, and their caches |
| `embeddings.py` | Local or OpenAI-compatible embeddings, off by default |
| `examples.py` | Example requests for each tool, written by you or by a model |
| `rerank.py` | Optional model reordering of the top 20 |
| `review.py` | Local page to approve or block tools |
| `server.py` | The four MCP tools, and the order every request goes through |
| `web.py` | `mount()` for FastAPI and Starlette, and the HTTP guard |
| `auth.py` | Signed tokens and revocation |
| `logins.py` | Ready-made login functions |
| `limits.py` | How often each caller may ask, and how many calls run at once |
| `middleware.py` | Your own checks around every request |
| `runner.py` | Checks approval, code hash and arguments; queues or runs calls |
| `worker.py` | Runs the function in a separate process |
| `state.py` | Pending calls, the audit log and revocations (SQLite, or your own store) |
| `readiness.py` | `toolscout check` |
| `cli.py` | The command line |
