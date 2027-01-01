# Python API

Everything your code imports comes from the `toolscout` package:

```python
from toolscout import Caller, Refused, ToolRequest, build, mount, register, tool
from toolscout import logins
```

Importing `toolscout` for `@tool` is light: the server parts are loaded only when you use `mount`, `register` or
`build`.

## Marking tools

### `@tool`

```python
tool(function=None, *, writes=False, roles=None, dangerous=False, examples=None)
```

Marks a function as a tool. Nothing is exposed until you `sync` and approve it. Use it bare (`@tool`) or with
settings (`@tool(writes=True)`).

| Argument | Type | Meaning |
|---|---|---|
| `writes` | `bool` | It changes data, so each call waits for a person. Detected changes count anyway |
| `roles` | `list[str]` | Only callers with one of these roles may see or call it |
| `dangerous` | `bool` | Never offered over HTTP unless `[approval] remote_dangerous` names it; always waits for a person |
| `examples` | `list[str]` | Up to 20 requests a user might type, used by search |

!!! warning "Write settings as plain values"
    ToolScout reads these from the **source code**, not at run time. Write them as literals
    (`roles=["admin"]`), not variables or expressions, and import exactly as `from toolscout import tool`. A
    setting it cannot read is an error reported by `sync`; the tool is left out rather than left open.

The function must be at the top level of its module, have a type hint on every parameter and a docstring. It may be
`async def`. See [writing tools](../guides/writing-tools.md).

### `Caller`

```python
@dataclass(frozen=True)
class Caller:
    user_id: str
    roles: tuple[str, ...] = ()

    def has_role(self, role: str) -> bool: ...
```

Who is calling. A tool parameter annotated `Caller` is filled in by the server with whoever your login says is
calling; the agent does not see it and cannot set it. Also what your login returns, and what middleware and
`limits_for` receive.

### `Refused`

```python
class Refused(Exception): ...
```

Raise it in your login (HTTP 401 with your message) or middleware (the agent sees your message).

### `ToolRequest`

```python
@dataclass(frozen=True)
class ToolRequest:
    action: str          # "search", "load", "call" or "status"
    caller: Caller | None = None
    tool_id: str = ""
    arguments: dict = {}
    query: str = ""
    call_id: str = ""
```

One request from an agent, as middleware sees it. A copy: changing it changes nothing that runs.

## Serving

### `mount`

```python
mount(app, root=".", path=None, token_env=None, allowed_origins=None, *,
      authenticate=None, middleware=(), limits_for=None) -> None
```

Adds an MCP route to a Starlette or FastAPI app, with login, origin check, size limit, rate limits and middleware.
Refuses to start when the chosen login is not set up.

| Argument | Default | Meaning |
|---|---|---|
| `app` | | Your Starlette / FastAPI app |
| `root` | `"."` | Project folder holding `toolscout.toml` and `toolscout.tools.json` |
| `path` | `[server] path` (`/mcp`) | Where to mount; served with a trailing slash |
| `token_env` | `[server] token_env` | Variable for the shared token |
| `allowed_origins` | `[server] allowed_origins` | Browser origins allowed |
| `authenticate` | `[auth] mode` | `f(request) -> Caller \| str \| None`, may be async. [Your own login](../guides/own-login.md) |
| `middleware` | `()` | `f(request, proceed)` functions, run after `[middleware] use` |
| `limits_for` | `[limits] per_caller` | `f(caller) -> dict \| None` |

```python
from fastapi import FastAPI
import toolscout

app = FastAPI()
toolscout.mount(app, authenticate=my_login)
```

### `register`

```python
register(mcp, root=".", prefix="", *, middleware=(), limits_for=None) -> None
```

Adds the four tools to a [FastMCP](https://gofastmcp.com) server you already have. `prefix` is put in front of the
four names to avoid clashes. Your server's own transport and auth apply; ToolScout cannot see who is calling, so
tools needing a caller are closed and limits do not apply (`limits_for` has no effect here). Over HTTP, dangerous
tools are not offered unless you name them. Use `mount` for identity and limits.

### `build`

```python
build(root=".", middleware_functions=(), limits_for=None) -> FastMCP
```

A complete server, as `toolscout mcp` runs it. Useful in tests and scripts with `fastmcp.Client(build("."))`.

## Ready-made logins

### `logins.api_keys`

```python
logins.api_keys(keys: dict, header: str = "authorization")
```

`keys` maps each key (at least 24 characters) to a `Caller` or a user id. With the default header, clients send
`Authorization: Bearer <key>`; with another header, the key itself. Keys are compared by SHA-256 digest in constant
time.

### `logins.trusted_header`

```python
logins.trusted_header(user="x-user-id", roles="", from_addresses=("127.0.0.1", "::1"))
```

Believes a user id (and comma-separated roles) set by your gateway, **only** from the listed addresses.

## Functions you write

| Setting | Signature | Notes |
|---|---|---|
| Login | `authenticate(request) -> Caller \| str \| None` | Starlette `Request`; may be async; raise `Refused` for 401 with a message |
| Middleware | `check(request: ToolRequest, proceed) -> result` | Ordinary function, not async. Call `proceed()` at most once and return its result |
| Per-caller limits | `limits_for(caller: Caller \| None) -> dict \| None` | Keys `calls_per_minute`, `calls_per_day`, `concurrent_calls`; whole numbers ≥ 0 |
| Embeddings | `embed(texts: list[str]) -> list[list[float]]` | |
| Rerank | `rerank(query: str, candidates: list[tuple[str, str]]) -> list[str]` | `(id, description)` in, ids out |
| Examples | `write_examples(tool_id: str, description: str) -> list[str]` | |
| Search | `search(query: str, tools: dict[str, str], limit: int) -> list[str]` | Ids, best first |
| Call store | `Store(root)` with `add`, `get`, `pending`, `claim`, `finish`, `audit`, `history`, `revoke`, `revoked_at`, `purge` | `claim` must be atomic |
| Limit counter | `factory(root)` returning an object with `take(key, rules) -> float` | Atomic; returns seconds to wait or 0 |

All of these run inside the ToolScout process and are trusted completely. They must not print to standard output,
or the stdio connection breaks; use `logging`.
