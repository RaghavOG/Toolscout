---
kind: area
id: server
title: MCP server, HTTP guard and login
summary: Offers four MCP tools over stdio or HTTP, and decides who is calling before anything else happens.
keywords: [MCP, server, HTTP, stdio, FastAPI, mount, login, authentication, token, JWT, API key, revoke, origin, 401, 403, health, search_tools, load_tool, call_tool, get_call]
sources:
  - src/toolscout/server.py
  - src/toolscout/web.py
  - src/toolscout/auth.py
  - src/toolscout/logins.py
  - tests/test_auth.py
  - tests/test_login.py
---

# MCP server, HTTP guard and login

The front door. Agents always see the same four tools: `search_tools`,
`load_tool`, `call_tool` and `get_call`. Over HTTP a guard identifies the caller
first.

## Where to start

- `src/toolscout/server.py#register` the four tools and the order of checks.
- `src/toolscout/web.py#_Guard` what happens to an HTTP request before MCP sees it.
- `src/toolscout/web.py#_access` how the login mode is chosen.

## How it is reached

- `toolscout mcp`, over stdio or HTTP `src/toolscout/cli.py`.
- `toolscout.mount(app)` inside a FastAPI or Starlette app `src/toolscout/web.py#mount`.
- `toolscout.register(mcp)` on your own FastMCP server `src/toolscout/server.py#register`.
- `GET /health`, on the standalone HTTP server only `src/toolscout/web.py:192`.

## What it depends on

[Search](search.md), [approvals](approvals.md), [execution](execution.md), and
[configuration](config-cli.md). FastMCP provides the protocol.

## Rules that must hold

- Agents see exactly four tools, and none of them approves anything `src/toolscout/server.py#register`.
- Every action goes through limits, then middleware, then the action `src/toolscout/server.py:57`.
- Identity comes only from the guard, never from what the agent sends `src/toolscout/server.py#_guarded`.
- With no identity (stdio, shared token, mode `none`, `register()`), tools that need a role or a `Caller` are neither found nor run `tests/test_auth.py:206`.
- HTTP keeps no session when callers are told apart, so none outlives its credentials `src/toolscout/web.py#_http_app`.
- A shared token needs at least 24 characters and a signing secret at least 32, or the server does not start `src/toolscout/web.py:113` `src/toolscout/web.py:120`.
- Tokens are HS256 only, and each check looks up revocation `src/toolscout/auth.py#verify`.
- The size cap counts bytes received, not the declared length `src/toolscout/web.py#_within`.

## Watch out for

- Mode `none` is refused on a public address by the standalone server, but `mount()` only logs a warning `src/toolscout/web.py:69` `src/toolscout/web.py:106`.
- The guard is what marks a request as remote. A server built with `register()` has no guard, so limits do not apply and dangerous tools are offered `src/toolscout/server.py#_guarded`.
- With your own login, the guard does not check revocation; your login must `src/toolscout/web.py#_own_login`.
- `trusted_header` checks the client address, but uvicorn's default replaces that address with `X-Forwarded-For` when the request comes from this computer. Behind a local proxy that sends the header, real requests are refused; and any local program can claim a listed address `src/toolscout/logins.py#trusted_header` `src/toolscout/web.py:78`.
- `toolscout token revoke` with an empty `--id` or `--user` revokes nobody: `--user` reports success and `--id` crashes `src/toolscout/cli.py:221`.
- There is no TLS here `src/toolscout/web.py:76`.

## Configuration

`server.*`, `auth.mode`, `auth.secret_env`, `limits.max_request_kb`,
`TOOLSCOUT_TOKEN`, `TOOLSCOUT_SECRET`

## Changing it safely

Covered by `tests/test_auth.py`, `tests/test_login.py`, `tests/test_limits.py`
and `tests/test_reliability.py`. The four tool names, their arguments and the
server instructions are repeated in `docs/reference/mcp-tools.md`.
