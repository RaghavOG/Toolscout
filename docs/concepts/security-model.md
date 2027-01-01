# Security model

ToolScout sits between a language model and your code. A model's choices can be steered by anything it reads (a
document, an email, a tool result), so ToolScout treats every agent request as untrusted and puts the decisions that
matter in the hands of people and code you control.

## Trust boundaries

```mermaid
flowchart LR
    subgraph Untrusted
        A["Agent and everything<br>it has read"]
    end
    subgraph Checked["Checked by ToolScout"]
        G["Origin, login,<br>size, limits"]
        R["Approved? Unchanged?<br>Role? Dangerous?<br>Arguments?"]
        P["Writes wait<br>for a person"]
    end
    subgraph Trusted["Trusted completely"]
        C["toolscout.toml, your login,<br>middleware, plugins"]
        T["Approved tool code<br>(separate process)"]
        H["People with access<br>to the project"]
    end
    A --> G --> R --> P --> T
    C -.-> G & R
    H -.->|approve| P
```

| Threat | Protection |
|---|---|
| The model calls a function nobody meant to expose | Only approved `@tool` functions exist for it |
| Code changes after approval | Every call re-checks hashes of the file and its imports; the worker re-checks the bytes it runs |
| Prompt injection makes the model change or delete data | Writes wait for a person who sees the arguments; dangerous tools are not offered over HTTP |
| A user reaches another user's records | Roles, a server-filled `Caller`, results visible only to their caller; the tool checks ownership |
| A user approves their own request | `approver_must_differ` |
| A runaway agent | Rate, daily and concurrency limits per user; request size limit; time limit per call |
| A tool crashes or hangs | Separate process, killed at the time limit |
| A web page calls the server from a browser | Origin allow-list |
| Secrets leak into tool code | Token and secret variables removed from the tool's environment |

## What ToolScout does
- A function is callable only after you approve it, and only while its code matches.
- Tools that change data wait for a person, on the command line or the review page. Each request runs at most once and expires after an hour.
- Approval is not available through MCP. With `approver_must_differ` (off by default), an approval is refused when
  the approver's name matches the asker's user id. The name is recorded; it is typed, not proven.
- **Dangerous tools** (detected deletes, processes, `eval`, or marked `dangerous=True`) are not offered over HTTP
  unless you name them (this includes a server of your own using `register()`), and always wait for a person,
  even if listed as trusted.
- The review page listens on 127.0.0.1 only, needs a secret that changes on every start, checks the Host header,
  runs no JavaScript, and approves a tool only if it is unchanged since the page was shown.
- Arguments are checked against the function's type hints.
- Tools run in a separate process with a time limit (30 seconds by default). The server token and signing
  secret variables are not passed to them.
- The HTTP route checks every request with the [login you choose](../guides/authentication.md): your own function, API keys,
  a gateway header, signed tokens, or one shared token. It refuses to start when that is not set up. With
  `mode = "none"`, `toolscout mcp` listens only on this computer; `mount()` cannot control where your app listens,
  so it only logs a warning. Requests from unlisted browser origins are rejected.
- A login function that fails refuses the request; its error goes to the server log, not to the caller.
- The HTTP route [limits](../guides/limits.md) how often and how much each user can send, and how many of their tools
  run at once. A broken limit or check refuses rather than lets through.
- When callers are identified: tools can be limited to roles; a `Caller` parameter is filled in by the server,
  never by the agent; and a call's result can be read only by whoever asked for it.

## What it does not do
- **`toolscout.toml` is as powerful as code.** It can import functions, choose where text is sent and which
  variable's key goes with it, and switch approval off for tools. Read it before using someone else's project.
  It is not covered by tool approval.
- **Your login function decides who is who.** ToolScout trusts whatever `Caller` it returns.
  `logins.trusted_header` is safe only when nothing but your gateway can reach the server.
- Custom login, search, model, limit and database functions, and middleware, run inside the ToolScout process and
  are trusted completely. They must not print, or the stdio MCP connection breaks.
- **It is not a sandbox.** Tool code has the server user's full access, including other environment variables and
  files such as the call database.
- **Write and danger detection are incomplete.** Installed libraries are judged by function name only, and effects
  decided at run time are missed, so a function that changes data can still run without approval. Label such functions `writes=True` or
  `dangerous=True`.
- **A tool must check record ownership itself.** A role says who may call it, not which records they may ask for.
- An agent with shell or file access to the project can run `approve` or edit the tool list. `--by` records a name;
  it does not prove who typed it.
- Anything that can read your terminal or browser history while `review` runs can use its link.
- With a shared token, or no login, nobody is identified: tools that ask for a role or a caller are closed.
- Signed tokens are only as safe as the secret and the places the tokens are kept. A stolen token works until it
  expires or you revoke it. Keep lifetimes short.
- The vectors of recent search wordings are shared between users, so a very fast search can hint that somebody
  searched the same words before.
- No TLS. Put it behind HTTPS.
- [Limits](../guides/limits.md) count requests that were let in. They do not slow down someone guessing tokens or keys,
  or sending bodies very slowly, and the built-in counts reset when the server restarts. Your gateway should cover
  those.
- Example requests written by a model (`[examples]`) change only the order of search results. The model sees each
  approved tool's id, description and parameter names.
- Child processes started by a tool may outlive the time limit.
- Change detection follows static imports of project files only. A new project file with the name of an installed library
  counts as a change when the tool imports that name. If only a library imports it, the library's own copy is used.
- Pending call arguments and results are stored unencrypted in `.toolscout/state.db`.
- Tool results are passed to the model as they are, including any prompt injection in them.

!!! warning "No independent security review"
    No independent security review has been done. Read [going to production](../guides/production.md) and run
    `toolscout check` before other people use your server.

## Reporting a problem
Open a private security advisory on the GitHub repository rather than a public issue.
