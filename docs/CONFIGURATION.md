# Configuration

All settings live in `toolscout.toml` in the project folder. All are optional. `init` writes the file,
`config` shows what is in use. A misspelled name is an error, not silently ignored.

## Your own models

Any server that speaks the OpenAI API (for example Ollama, vLLM, LM Studio or a gateway):

```toml
[embeddings]
provider = "openai"
base_url = "http://localhost:11434/v1"
model = "nomic-embed-text"

[rerank]
provider = "openai"
base_url = "http://localhost:11434/v1"
model = "llama3.1"
json_mode = false          # if your server rejects response_format
api_key_env = "MY_API_KEY" # only if the server needs a key
```

`OPENAI_API_KEY` is sent only to OpenAI's own address. For any other address, name the variable yourself.

Or your own functions, from a module in the project:

```toml
embeddings = "my_plugins:embed"
rerank = "my_plugins:rerank"
examples = "my_plugins:write_examples"
```

```python
def embed(texts: list[str]) -> list[list[float]]: ...
def rerank(query: str, candidates: list[tuple[str, str]]) -> list[str]: ...  # (id, description) -> ids
def write_examples(tool_id: str, description: str) -> list[str]: ...       # requests a user might type
```

The agent's own model is chosen in your MCP client, not here.

## Example requests

```toml
[examples]
provider = "openai"        # "none" (default), "openai" or "module:function"
model = "gpt-4o-mini"
count = 5                  # requests written per tool
workers = 8                # tools written at the same time
base_url = "https://api.openai.com/v1"
api_key_env = ""
timeout = 30
```

When a tool is approved, a model writes requests a user might type for it; search then also matches those. Sends
each approved tool's id, description and parameter names. See [search](SEARCH.md).

## Your own search engine or vector database

```toml
[search]
provider = "my_plugins:search"
```

```python
def search(query: str, tools: dict[str, str], limit: int) -> list[str]:
    """tools maps id -> searchable text. Return ids, best first."""
```

You keep your index in step with `tools`. Unknown ids are dropped, so unapproved tools never appear.
`tools` is always every approved tool. When the caller may not use them all, `limit` is raised and ToolScout
removes the others from what you return.
If the function raises, the built-in search is used.

## Caching

Search keeps approved tools and their vectors in memory. It reads them again only when `toolscout.tools.json`
changes, so approving or blocking a tool takes effect on the next search without a restart.

With embeddings on, `sync`, `allow` and approval on the review page embed new or reworded **approved** tools
straight away, so nobody's first search has to wait. If that fails, the command still succeeds and a later
search tries again. `sync --check` sends nothing.

The vectors of the last 256 requests are remembered, so a request worded exactly the same is not sent to the
model again:

```toml
[search]
query_cache = 256   # 0 switches it off
```

If you change the code of your own `embed` function but not its name, delete `.toolscout/index.db` and restart.

## Faster vector search (numpy, optional)

```powershell
.\.venv\Scripts\python.exe -m pip install -e "C:\path\to\toolscout[fast]"
```

With vectors on, ToolScout then holds and compares them with [numpy](https://numpy.org). There is nothing to
set: it is used whenever it can be imported, and without it plain Python lists give the same ranking.

Measured on a Windows laptop with 1,536-number vectors ([comparison](../benchmarks/results_v6_numpy.md), [in the finished server](../benchmarks/results_v7_numpy_added.md)):

| Tools | Compare without / with | Extra memory without / with |
|---|---|---|
| 100 | 2 ms / under 0.1 ms | 6 MB / 10 MB |
| 1,000 | 17 ms / under 1 ms | 61 MB / 15 MB |
| 5,000 | 184 ms / about 2 ms | 309 MB / 40 MB |

It is worth installing from a few hundred tools. It does not shorten the wait for the embedding model.

By default numpy also sets memory aside for every processor, about 500 MB on a 16 processor machine, most of it
never used. `toolscout mcp` loads numpy with one thread to avoid this; tools it runs are not affected. If you use
`mount()` or `register()` inside your own app, ToolScout leaves your numpy settings alone. To choose yourself,
set `OPENBLAS_NUM_THREADS` before starting.

## Your own database for calls and the audit log

```toml
[storage]
directory = ".toolscout"          # where the SQLite files go
state = "my_plugins:PostgresStore"
```

The value is called with the project path and must return an object with these methods, as on
`toolscout.state.SqliteStore`: `add`, `get`, `pending`, `claim`, `finish`, `audit`, `history`, and for
[signed tokens](ACCESS.md) `revoke` and `revoked_at`. `add` must keep every field it is given, including `caller`,
and `audit` is passed a fifth argument, the user, when one is known.
`claim` must be atomic, for example `UPDATE ... WHERE id = ? AND status = 'pending'` and check one row
changed. Otherwise a write could run twice. Only SQLite is included; no Postgres store is shipped.

## Databases and URLs your tools use

Your functions connect however they already do. To give them variables from a file:

```toml
[run]
env_file = "tools.env"     # DATABASE_URL=..., API_BASE_URL=...
hide_env = ["ADMIN_KEY"]   # never passed to tool code
```

## Approval rules

```toml
[approval]
# A call waits for a person if the tool has any of these detected effects.
effects = ["database-write", "file-write", "delete", "process", "network-write", "state-write", "dynamic"]
trusted = ["reports:build_summary"]  # false alarms: run without asking
dangerous = ["delete", "process", "dynamic"]  # not offered over HTTP, always wait for a person
remote_dangerous = []               # dangerous tools you do want offered over HTTP, by id
approver_must_differ = false        # true: approve needs --by, and not the person who asked
```

Also available: `database-read`, `network-read`. `trusted` never overrides `@tool(writes=True)` or a dangerous
tool. Run `sync` after changing these; affected tools go back to review. See [dangerous tools](ACCESS.md#dangerous-tools).

## Running tools

```toml
[run]
python = ".venv/Scripts/python.exe"  # interpreter for tool code
timeout = 30
max_result_chars = 100000
approval_expiry = 3600              # seconds a queued write stays approvable
```

## MCP server

```toml
[server]
name = "acme-tools"
instructions = "Tools for the Acme order system."
transport = "http"                  # or "stdio"
host = "127.0.0.1"
port = 8000
path = "/mcp"
token_env = "ACME_MCP_TOKEN"        # 24+ characters
allowed_origins = ["https://app.example.com"]
```

## Who may connect

```toml
[auth]
mode = "shared"                     # "none", "shared", "signed" or "module:function" (your own login)
secret_env = "TOOLSCOUT_SECRET"     # signing secret for "signed", 32+ characters
```

`toolscout.mount(app, authenticate=...)` overrides `mode`. See [access](ACCESS.md).

## Limits and your own checks

```toml
[limits]
calls_per_minute = 60               # 0 switches a limit off
calls_per_day = 2000
concurrent_calls = 4
max_request_kb = 64
backend = "memory"                  # or "module:factory"
per_caller = ""                     # "module:function": different limits for some callers

[middleware]
use = []                            # e.g. ["my_checks:office_hours"]
```

`toolscout.mount(app, middleware=[...], limits_for=...)` does the same in code. See
[limits and your own checks](LIMITS.md).

## Other

```toml
[search]
limit = 5
max_limit = 20
query_cache = 256

[scan]
exclude = ["migrations", "app/legacy"]
```

## Settings you can also give in code

| In code | In `toolscout.toml` |
|---|---|
| `mount(app, authenticate=f)` | `[auth] mode = "module:function"` |
| `mount(app, middleware=[f])`, `register(mcp, middleware=[f])` | `[middleware] use = [...]` (both run: the file's first) |
| `mount(app, limits_for=f)` | `[limits] per_caller` |
| `mount(app, path=..., token_env=..., allowed_origins=...)` | `[server]` |
| `@tool(writes=, roles=, dangerous=, examples=)` | `[approval]`, for detected effects |

## Not configurable

The parameter types allowed, the four MCP tools' behaviour, the tool list's file name, and the rule that
nothing runs until approved. Tools from other MCP servers cannot be added to the search.
