# Configuration

All settings live in `toolscout.toml` in the project folder. Every one is optional. `toolscout init` writes a
commented file with the defaults; `toolscout config` prints what is in use. **A misspelled name is an error**, never
silently ignored, so a typo cannot leave something open.

```toml title="toolscout.toml: a typical production file"
[embeddings]
provider = "openai"
model = "text-embedding-3-small"

[examples]
provider = "openai"

[auth]
mode = "myapp.login:authenticate"

[approval]
approver_must_differ = true

[limits]
per_caller = "myapp.login:limits_for"

[server]
name = "acme-tools"
allowed_origins = ["https://app.example.com"]
```

## `[embeddings]`

Vector search. Without it, search uses keywords only. See [better search](../guides/search-tuning.md).

| Key | Default | Meaning |
|---|---|---|
| `provider` | `"none"` | `"none"`, `"openai"` (any OpenAI-compatible URL), `"local"` (fastembed), or `"module:function"` |
| `model` | `""` | Model name, e.g. `"text-embedding-3-small"` |
| `base_url` | `https://api.openai.com/v1` | Server address |
| `api_key_env` | `""` | Variable holding the key. Empty: `OPENAI_API_KEY` for OpenAI's own address, no key elsewhere |
| `timeout` | `30` | Seconds per request |
| `batch_size` | `100` | Texts per request |

Shortcut for your own function: `embeddings = "my_plugins:embed"` at the top level.

## `[rerank]`

A model reorders the best candidates. Slower, a little more accurate.

| Key | Default | Meaning |
|---|---|---|
| `provider` | `"none"` | `"none"`, `"openai"`, or `"module:function"` |
| `model` | `"gpt-4o-mini"` | Chat model |
| `base_url`, `api_key_env`, `timeout` | as above, `15` s | |
| `candidates` | `20` | How many search results the model reorders |
| `json_mode` | `true` | Ask for JSON output; set `false` if your server rejects `response_format` |

## `[examples]`

A model writes requests a user might type for each approved tool; search also matches those.

| Key | Default | Meaning |
|---|---|---|
| `provider` | `"none"` | `"none"`, `"openai"`, or `"module:function"` |
| `model` | `"gpt-4o-mini"` | Chat model |
| `base_url`, `api_key_env`, `timeout` | as above, `30` s | |
| `count` | `5` | Requests written per tool |
| `workers` | `8` | Tools written at the same time |

## `[search]`

| Key | Default | Meaning |
|---|---|---|
| `provider` | `"builtin"` | Or `"module:function"`: [your own search engine](../guides/custom-backends.md#your-own-search-engine-or-vector-database) |
| `limit` | `5` | Results when the agent does not say |
| `max_limit` | `20` | Most results an agent may ask for |
| `query_cache` | `256` | Request vectors remembered; `0` off |

## `[approval]`

| Key | Default | Meaning |
|---|---|---|
| `effects` | every change[^1] | Detected effects that make a call wait for a person |
| `trusted` | `[]` | Tool ids that run without waiting despite detected effects (false alarms) |
| `dangerous` | `["delete", "process", "dynamic"]` | Effects that make a tool [dangerous](../guides/dangerous-tools.md) |
| `remote_dangerous` | `[]` | Dangerous tool ids you do want offered over HTTP |
| `approver_must_differ` | `false` | `approve` needs `--by`, and not the person who asked |

[^1]: `database-write`, `file-write`, `delete`, `process`, `network-write`, `library-write`, `state-write`, `dynamic`.
    Also available: `database-read`, `network-read`, `library-call`. Add `library-call` to be asked about every function
    whose code ToolScout cannot read.

`trusted` never overrides `@tool(writes=True)` or a dangerous tool. Run `sync` after changing these; affected tools
go back to review.

## `[run]`

How tool code runs.

| Key | Default | Meaning |
|---|---|---|
| `python` | `""` (ToolScout's own) | Interpreter for tool code, e.g. `".venv/Scripts/python.exe"` |
| `timeout` | `30` | Seconds before a call is stopped |
| `max_result_chars` | `100000` | Longer results are refused |
| `approval_expiry` | `3600` | Seconds a queued write stays approvable |
| `env_file` | `""` | File of `NAME=value` lines given to tool code (`DATABASE_URL=...`) |
| `hide_env` | `[]` | Variables never passed to tool code. `TOOLSCOUT_TOKEN`, `TOOLSCOUT_SECRET` and the configured `token_env` / `secret_env` are always hidden |

## `[scan]`

| Key | Default | Meaning |
|---|---|---|
| `exclude` | `[]` | Folder names or paths from the root, e.g. `["migrations", "app/legacy"]`. Always skipped: `.venv`, `venv`, `.git`, `__pycache__`, `node_modules`, `.toolscout`, `site-packages`, `.tox`, `.nox`, `tests`, `build`, `dist` |

## `[storage]`

| Key | Default | Meaning |
|---|---|---|
| `directory` | `".toolscout"` | Where the SQLite files and caches go |
| `state` | `"sqlite"` | Or `"module:Class"`: [your own store](../guides/custom-backends.md#your-own-database-for-calls-and-the-audit-log) |

## `[auth]`

| Key | Default | Meaning |
|---|---|---|
| `mode` | `"shared"` | `"none"`, `"shared"`, `"signed"`, or `"module:function"` ([your own login](../guides/own-login.md)) |
| `secret_env` | `"TOOLSCOUT_SECRET"` | Variable holding the signing secret for `"signed"` (32+ characters) |

`mount(app, authenticate=...)` overrides `mode`.

## `[limits]`

Applied on the HTTP route. See [limits](../guides/limits.md).

| Key | Default | Meaning |
|---|---|---|
| `calls_per_minute` | `60` | Requests per user in any 60 s; `0` off |
| `calls_per_day` | `2000` | Requests per user in any 24 h |
| `concurrent_calls` | `4` | Tools running at once per user |
| `max_request_kb` | `64` | Largest request body; HTTP 413 above |
| `backend` | `"memory"` | Or `"module:factory"` for a shared counter |
| `per_caller` | `""` | `"module:function"` returning different limits for some callers |

## `[middleware]`

| Key | Default | Meaning |
|---|---|---|
| `use` | `[]` | `"module:function"` checks run around every request. See [middleware](../guides/middleware.md) |

## `[server]`

| Key | Default | Meaning |
|---|---|---|
| `name` | `"toolscout"` | Server name shown to clients |
| `instructions` | `""` (built-in text) | Instructions sent to the agent; replaces the default |
| `transport` | `"stdio"` | `"stdio"` or `"http"`, for `toolscout mcp` |
| `host` | `"127.0.0.1"` | Address for `mcp --transport http` |
| `port` | `8000` | |
| `path` | `"/mcp"` | |
| `token_env` | `"TOOLSCOUT_TOKEN"` | Variable holding the shared token (24+ characters) |
| `allowed_origins` | `[]` | Browser origins allowed to call; others get 403. Requests without an `Origin` header are allowed |

## Environment variables

| Variable | Used for |
|---|---|
| `TOOLSCOUT_TOKEN` | The shared token (`[server] token_env`) |
| `TOOLSCOUT_SECRET` | The signing secret (`[auth] secret_env`) |
| `OPENAI_API_KEY` | Embeddings, rerank and examples at OpenAI's own address |
| `OPENBLAS_NUM_THREADS` | numpy threads; with vector search on, `toolscout mcp` loads numpy with 1 unless this or `OMP_NUM_THREADS` is set |

Model API keys may also be put in a `.env` file in the project folder. The token and the signing secret must be
real environment variables, set when the server starts. ToolScout never prints any of their values.

## Settings you can also give in code

| In code | In `toolscout.toml` |
|---|---|
| `mount(app, authenticate=f)` | `[auth] mode = "module:function"` |
| `mount(app, middleware=[f])`, `register(mcp, middleware=[f])` | `[middleware] use` (both run: the file's first) |
| `mount(app, limits_for=f)` | `[limits] per_caller` |
| `mount(app, path=, token_env=, allowed_origins=)` | `[server]` |
| `@tool(writes=, roles=, dangerous=, examples=)` | `[approval]`, for detected effects |

## Not configurable

The parameter types allowed, the four MCP tools' behaviour, the tool list's file name, and the rule that nothing
runs until approved. Tools from other MCP servers cannot be added to the search.
