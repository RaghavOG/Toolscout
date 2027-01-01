# Changes

## Unreleased

- `toolscout token revoke` refuses an empty `--id` or `--user` instead of reporting success or crashing, and says so when a custom store cannot revoke.
- Corrections across the documentation.

## 0.3.2

The package page only; the code is the same as 0.3.1.

- Installation instructions now say `pip install toolscout`, with links to the package, documentation and source.
- More keywords and classifiers, so the package is easier to find.

## 0.3.1

### Fixed: security
- `register()` on your own MCP server offered dangerous tools over HTTP. They are now hidden there too, unless
  `[approval] remote_dangerous` names them.
- A token variable named only in `mount(token_env=...)` was passed on to tool code.
- Model requests followed redirects and sent the API key to the new address. Redirects are now refused.
- A project file imported by a tool was checked before the call but not on the bytes that ran.

### New
- `toolscout purge --days N` deletes old calls, their arguments and results, and old log entries.
  A custom store needs a `purge(before)` method for it.

## 0.3.0

**Run `toolscout sync` and approve your tools again after upgrading.** Code is hashed in a new way, and more changes are
detected, so every tool goes back to review once.

### Fixed: changes that ran without asking
These were not detected, so a tool doing them could run without a person:
- HTTP clients kept in a variable (`httpx.Client()`, `requests.Session()`), `httpx.stream`, `http.client`.
- Functions re-exported by a package, called through a class's `__init__`, handed on (`map(os.remove, ...)`), or kept in a
  dictionary. Helpers in `src/` layouts and in folders named `build`, `dist` or `tests`.
- SQL with a second statement after `;`, `EXPLAIN ANALYZE` of a write, `SELECT ... INTO`, `PRAGMA name = value`.
- `Path.rename`, `gzip.open(..., "w")`, `asyncio` and `multiprocessing` processes, `pickle.loads`.
- A function defined twice in a file: the first was reviewed, the second ran. Now refused.
- Project methods named like those of built-in types: a `get()` that deletes a file.
- SQL with a second statement after a quoted `--`, `PRAGMA name(value)`, and SQL returned by a function of your own.
- A new project file with the name of an installed library ran in its place without a review.

### Fixed: reliability
- Tools approved on Python 3.12 were refused as changed on 3.13.
- `sync` could take minutes on code with many layers of helpers, and read virtual environments not named `venv`.
- A tool that died while writing its result, a busy database or a killed process left the call "running" for ever.
- A call that had finished was marked failed when the audit log could not be written.
- Long results in Hindi, Chinese and other languages were refused below `max_result_chars`.
- Keyword search ignored words outside the Latin alphabet.
- `@toolscout.tool` was silently ignored.

### New
- `library-write`: a function of an installed library that sounds like a change (`stripe.Refund.create`) waits for a
  person. `library-call` shows the rest.
- Waiting calls on the review page, with buttons to approve or deny.
- `toolscout connect`, `toolscout init --sample`, `toolscout --version`, and `GET /health`.
- Tools may return dates, `Decimal`, `UUID`, enums, sets, dataclasses and Pydantic models.
- When a tool fails, its traceback is written to the server's log.
- With five tools or fewer, search returns all of them, best first.
- Docs: use cases with tested code, and a full system design.

## 0.2.0

### Who may connect
- Choose how callers are identified: `[auth] mode = "none"`, `"shared"`, `"signed"`, or your own login as
  `"module:function"` or `toolscout.mount(app, authenticate=...)`. Your function gets the request and returns a
  `Caller`, a user id or `None`; it may be async.
- Ready-made logins: `toolscout.logins.api_keys` and `toolscout.logins.trusted_header`.
- `mode = "none"` only listens on this computer.
- Signed per-user tokens (JWT), roles, a server-filled `Caller` parameter, results visible only to whoever asked,
  and revocation.

### What agents may do
- Dangerous tools (detected deletes, processes, `eval`, or `@tool(dangerous=True)`) are not offered over HTTP unless
  named in `[approval] remote_dangerous`, and always wait for a person.
- `[approval] approver_must_differ`: `approve --by NAME` is required and cannot be the person who asked. Approvals
  are recorded in the log.

### Limits and checks
- Per-user rate limits (minute and day), concurrent calls, request size. `0` turns one off.
- Different limits per caller: `[limits] per_caller` or `mount(limits_for=...)`.
- Middleware around every request, from `toolscout.toml` or `mount(middleware=[...])` / `register(middleware=[...])`.

### Search
- Example requests: `@tool(examples=[...])`, or `[examples] provider = "openai"` to have a model write them when a
  tool is approved. A tool scores the average of its description match and its best example match. At 1,000 tools,
  vaguely worded requests found in the top 5 rose from 51.5% to 66% (68% with reranking), and plainly worded
  ones from 94.5% to 98.5%, in the benchmark.
- `search_tools` returns each tool's parameters, so agents can call without `load_tool`.
- The server sends instructions telling agents to use a tool rather than explain. With a real agent at 1,000 tools,
  plainly worded requests: right tool 61% -> 79%, answered in words instead 26 -> 11 of 100, 5.4 s -> 3.9 s.
  Vaguely worded ones barely changed (24% -> 26%).
- Optional numpy for faster vector search and less memory; tools and vectors cached in memory; tools embedded
  during `sync` and `allow`.

### Production
- `toolscout check`: what to fix before others use the server.
- New guides: production, search, architecture; access, limits and configuration rewritten.

## 0.1.0

First release: `@tool`, static scanning, approval, review page, keyword and vector search, reranking, per-call
approval for writes, audit log, FastAPI mounting.
