# Going to production

Read this before other people or other machines use your ToolScout server. Then run:

```powershell
toolscout check
```

It lists what to fix (`problem`), what to decide (`warning`) and what to know (`note`), and exits with 1 when there
is a problem, so you can run it in CI.

## 1. Decide how callers are identified

| Situation | Setting | Guide |
|---|---|---|
| Your app already has a login | `mount(app, authenticate=your_function)` | [Use your app's own login](own-login.md) |
| Callers have API keys | `authenticate=toolscout.logins.api_keys(...)` | [Ready-made logins](own-login.md#ready-made-logins) |
| A gateway logs people in | `authenticate=toolscout.logins.trusted_header(...)` | same |
| No login, but you need per-user access | `[auth] mode = "signed"` | [Signed tokens](signed-tokens.md) |
| One trusted service | `[auth] mode = "shared"` | [One shared token](authentication.md#one-shared-token) |
| Only you, on your computer | stdio, or `mode = "none"` | [No login](authentication.md#no-login) |

If you need roles, per-user limits or private results, pick one of the first four.

## 2. Decide what agents may do

- Approve only the tools you need: `toolscout review`.
- Give tools that should not be open to everyone `roles=[...]`, and tools that touch one person's records a `Caller`
  parameter that **your code checks**.
- Keep dangerous tools (delete, run commands, `eval`, anything you mark `dangerous=True`) off HTTP. Name one in
  `[approval] remote_dangerous` only if you really need it there.
- Turn on `[approval] approver_must_differ = true`, and decide who approves calls and how often they look at
  `toolscout pending` (a waiting call expires after `[run] approval_expiry`, one hour by default).

## 3. Put HTTPS and a gateway in front

ToolScout's HTTP server has no TLS. Tokens, cookies and keys travel with every request, so:

- Run it behind a reverse proxy that terminates HTTPS (Caddy, nginx, a cloud load balancer).
- Let the proxy also limit requests **before** they are authenticated, by IP address. ToolScout's own limits count
  only callers it has already let in, so they do not slow down someone guessing tokens.
- Keep the body size limit at the proxy at or below `[limits] max_request_kb`.
- List your web app's origins in `[server] allowed_origins` if a browser page talks to the server.

## 4. Keep secrets out of the project

- Signing secrets, shared tokens and API keys go in environment variables set by your process manager or secret
  store. Never in `toolscout.toml` or git.
- ToolScout never hands `TOOLSCOUT_TOKEN`, `TOOLSCOUT_SECRET`, or the variables named in `[server] token_env` and
  `[auth] secret_env`, to tool code. Add any others to `[run] hide_env`.
- Commit `toolscout.toml` and `toolscout.tools.json`. Ignore `.toolscout/` and `.env`.

## 5. Run tools with as little power as possible

Tools are **not sandboxed**: each call runs in a new Python process as the same operating-system user as the
server. Run the server as a dedicated user, or in a container, that can reach only what the tools need: their
database with a role of limited rights, not your admin account.

Set `[run] timeout` to the longest a tool should take.

## 6. Processes and machines

| Setup | Works as is | Needs |
|---|---|---|
| One process, one machine | Yes | Nothing |
| Several processes (for example `uvicorn --workers 4`) | Calls, approvals, revocations (shared SQLite file) | Shared counting for limits: `[limits] backend` |
| Several machines | | Your own `[storage] state` (for example Postgres) and `[limits] backend` (for example Redis) |

Limits and the search cache are held per process. With the built-in memory counting, four workers each allow the
full limit. See [several server processes](custom-backends.md#several-server-processes).

## 7. Search that finds the right tool

- Write a docstring for every tool: its first line is what agents and reranking see.
- Turn on vector search (`embeddings = "openai"` or `"local"`). Keywords alone miss most vaguely worded requests.
- Turn on example requests (`[examples] provider = "openai"`), or write your own with `@tool(examples=[...])`.
- With many tools, install `toolscout[fast]`.

See [search](search-tuning.md) for measured results.

## 8. Watch it

- `toolscout log` shows requests, approvals, refusals and failures, with the user. It never stores arguments or
  results in the log.
- ToolScout logs through Python's `logging` under the `toolscout` name: refused limits, broken logins, failed
  middleware, search falling back to keywords. Send those to your log system.
- For your own records or alerts, add a [middleware](middleware.md) function.
- Calls, with their arguments and results, are kept until you delete them. To keep 90 days, run this on a schedule:
  `toolscout purge --days 90`. It never deletes a call that can still be approved or is running.

## 9. Back up and upgrade

- `.toolscout/state.db` holds waiting calls, their results, the audit log and revocations. Back it up, or use your
  own store. `.toolscout/index.db` and `examples.json` are caches and can be deleted.
- After upgrading ToolScout, run `toolscout sync` and `toolscout check`. Tools whose settings are read differently
  go back to review rather than staying open.

## 10. CI

```powershell
toolscout sync --check
toolscout check
```

The first fails when code changed without the tool list being updated; the second when the settings would leave
the server open or unable to start.

## What ToolScout does not do

No independent security review has been done. It does not sandbox tool code, prove that a tool is read-only,
encrypt stored arguments and results, or stop prompt injection in tool results. See [SECURITY.md](../concepts/security-model.md).
