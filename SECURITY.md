# Security model

## What ToolScout does
- A function is callable only after you approve it, and only while its code matches.
- Tools marked `writes=True` wait for `toolscout approve <id>`. Each request runs at most once and expires after an hour.
- Approval is not available through MCP.
- Arguments are checked against the function's type hints.
- Tools run in a separate process with a 30 second limit. `TOOLSCOUT_TOKEN` is not passed to them.
- The web route needs a token of 24+ characters and rejects requests from unlisted browser origins.

## What it does not do
- **It is not a sandbox.** Tool code has your user's full access, including other environment variables.
- **Write detection is incomplete.** Effects inside installed libraries or decided at run time are missed,
  so a function that changes data can still run without approval. Label such functions `writes=True`.
- An agent with shell or file access to the project can run `approve` or edit the tool list.
- One shared token: no per-user identity or permissions.
- No rate limiting, TLS or OAuth. Put it behind HTTPS and your own gateway before exposing it.
- Child processes started by a tool may outlive the time limit.
- Change detection follows static imports of project files only.
- Pending call arguments and results are stored unencrypted in `.toolscout/state.db`.
- Tool results are passed to the model as they are, including any prompt injection in them.
