# Security model

## What ToolScout does
- A function is callable only after you approve it, and only while its code matches.
- Tools marked `writes=True` wait for `toolscout approve <id>`. Each request runs at most once and expires after an hour.
- Approval is not available through MCP.
- The review page listens on 127.0.0.1 only, needs a secret that changes on every start, checks the Host header,
  runs no JavaScript, and approves a tool only if it is unchanged since the page was shown.
- Arguments are checked against the function's type hints.
- Tools run in a separate process with a time limit (30 seconds by default). The server token variable is not
  passed to them.
- The web route needs a token of 24+ characters and rejects requests from unlisted browser origins.

## What it does not do
- **`toolscout.toml` is as powerful as code.** It can import functions, choose where text is sent and which
  variable's key goes with it, and switch approval off for tools. Read it before using someone else's project.
  It is not covered by tool approval.
- Custom search, model and database functions run inside the ToolScout process. They must not print, or the
  stdio MCP connection breaks.
- **It is not a sandbox.** Tool code has your user's full access, including other environment variables.
- **Write detection is incomplete.** Effects inside installed libraries or decided at run time are missed,
  so a function that changes data can still run without approval. Label such functions `writes=True`.
- An agent with shell or file access to the project can run `approve` or edit the tool list.
- Anything that can read your terminal or browser history while `review` runs can use its link.
- One shared token: no per-user identity or permissions.
- No rate limiting, TLS or OAuth. Put it behind HTTPS and your own gateway before exposing it.
- Child processes started by a tool may outlive the time limit.
- Change detection follows static imports of project files only.
- Pending call arguments and results are stored unencrypted in `.toolscout/state.db`.
- Tool results are passed to the model as they are, including any prompt injection in them.
