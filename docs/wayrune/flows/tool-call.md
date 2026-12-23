---
kind: flow
id: tool-call
title: Calling a tool
summary: Every check between an agent's call_tool request and its result, and where a write stops to wait.
keywords: [call_tool, run tool, execute, worker, login, limit, middleware, refused, timeout, audit, result]
sources:
  - src/toolscout/server.py
  - src/toolscout/web.py
  - src/toolscout/auth.py
  - src/toolscout/limits.py
  - src/toolscout/middleware.py
  - src/toolscout/runner.py
  - src/toolscout/worker.py
  - src/toolscout/state.py
  - src/toolscout/registry.py
---

# Calling a tool

Trigger: an agent calls `call_tool(tool_id, arguments)`. Over stdio, steps 1, 2
and 3 do not happen and there is no caller identity.

## Steps

1. The guard refuses unlisted browser origins, then checks the login `src/toolscout/web.py#_Guard`. Signed tokens are also checked against revocations `src/toolscout/auth.py#verify`.
2. The body is read up to `limits.max_request_kb` `src/toolscout/web.py#_within`.
3. The request counts towards the limits and takes a concurrent-call place `src/toolscout/limits.py#Limiter`.
4. Middleware runs with a copy of the arguments `src/toolscout/middleware.py#run`.
5. The tool must be allowed for this caller, reachable over this connection, approved, and unchanged `src/toolscout/registry.py#usable`.
6. Argument names and top-level types are checked `src/toolscout/registry.py#check_arguments`.
7. **A write stops here.** It is stored as pending and the agent gets a `call_id` `src/toolscout/runner.py:34`. See [call-approval](call-approval.md).
8. A read starts a worker process with a filtered environment and a timeout `src/toolscout/runner.py#_execute`.
9. The worker checks the file's hash again, fills in the `Caller`, and runs the function `src/toolscout/worker.py#run`.
10. The result comes back through a temporary file, is checked for size, and is returned `src/toolscout/runner.py:127`.

## When it fails

- **Retries:** nothing recognises a repeated request. A read runs again, and a write request creates a second pending call `src/toolscout/state.py:110`.
- **Trusted tools:** a tool in `approval.trusted` can change data at once. If it times out, the agent sees an error although changes may have been made `src/toolscout/registry.py:46` `src/toolscout/runner.py:123`.
- **Middleware that fails after `proceed()`:** the function has already run, but the agent gets an error `src/toolscout/middleware.py:58`.
- **Audit gaps:** login, origin, size, limit and argument refusals are not in the audit table, and an unexpected error leaves `started` with no ending `src/toolscout/runner.py:143`.
- **Several server processes:** each allows the full number of concurrent calls, even with a shared counter `src/toolscout/limits.py:102`.
- **Tool errors:** the exception type and message reach the agent; the traceback stays in the server log `src/toolscout/runner.py:140`.

## Not followed

The path inside FastMCP and the MCP transport, including what happens when a
client disconnects during a call.
