# Security model

## What ToolScout does
- A function is callable only after you approve it, and only while its code matches.
- Tools marked `writes=True` wait for `toolscout approve <id>`. Each request runs at most once and expires after an hour.
- Approval is not available through MCP.
- The review page listens on 127.0.0.1 only, needs a secret that changes on every start, checks the Host header,
  runs no JavaScript, and approves a tool only if it is unchanged since the page was shown.
- Arguments are checked against the function's type hints.
- Tools run in a separate process with a time limit (30 seconds by default). The server token and signing
  secret variables are not passed to them.
- The web route needs a token of 24+ characters and rejects requests from unlisted browser origins.
- The HTTP route [limits](docs/LIMITS.md) how often and how much each user can send, and how many of their
  tools run at once.
- With [signed tokens](docs/ACCESS.md): each user has their own expiring, revocable token; tools can be limited
  to roles; a `Caller` parameter is filled in by the server, never by the agent; and a call's result can be read
  only by whoever asked for it.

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
- The default is one shared token, with no per-user identity. Tools that ask for a role or a caller are then
  closed to everyone.
- Signed tokens are only as safe as the secret and the places the tokens are kept. A stolen token works until it
  expires or you revoke it. Keep lifetimes short.
- **A tool must check record ownership itself.** A role says who may call it, not which records they may ask for.
- Tool code runs as your user: it is not given the signing secret, but could look for it, or change the stored
  revocations, on disk.
- Whoever approves a call may be the person who asked for it.
- The vectors of recent search wordings are shared between users, so a very fast search can hint that somebody
  searched the same words before.
- No TLS or OAuth. Put it behind HTTPS and your own gateway before exposing it.
- [Limits](docs/LIMITS.md) count requests that have a valid token. They do not slow down someone guessing tokens
  or sending bodies very slowly, and they reset when the server restarts. Your gateway should cover those.
- Middleware is your own code inside the server process and is trusted completely.
- Child processes started by a tool may outlive the time limit.
- Change detection follows static imports of project files only.
- Pending call arguments and results are stored unencrypted in `.toolscout/state.db`.
- Tool results are passed to the model as they are, including any prompt injection in them.
