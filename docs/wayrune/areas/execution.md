---
kind: area
id: execution
title: Running calls, state and limits
summary: Runs reads in a worker process, holds writes until a person approves them, and applies rate limits and middleware.
keywords: [run, call, worker, subprocess, timeout, pending call, approve, deny, audit log, rate limit, concurrency, middleware, result too large, environment, secrets, SQLite]
sources:
  - src/toolscout/runner.py
  - src/toolscout/worker.py
  - src/toolscout/state.py
  - src/toolscout/limits.py
  - src/toolscout/middleware.py
  - tests/test_limits.py
  - tests/test_reliability.py
---

# Running calls, state and limits

Everything between "the agent asked for this tool" and "here is the result".
Reads run at once in a separate process. Writes are stored and run only after a
person approves them.

## Where to start

- `src/toolscout/runner.py#call` the split between running now and waiting.
- `src/toolscout/runner.py#approve` every check made again before a write runs.
- `src/toolscout/worker.py#run` what happens inside the worker process.
- `src/toolscout/state.py#SqliteStore` the stored calls, audit events and revocations.

## How it is reached

- `call_tool` and `get_call` in `src/toolscout/server.py`.
- `toolscout approve`, `deny`, `pending` and `log` in `src/toolscout/cli.py`, and the [review page](approvals.md).
- `src/toolscout/server.py#register` builds the limiter and the middleware chain.

## What it depends on

[Approvals](approvals.md) for the checks, [server](server.md) for revocation,
[scanning](scanning.md) for the code hash, and [state](../data/state.md). Limits,
state and middleware can each be replaced by a `module:function`.

## Rules that must hold

- A tool that writes never runs from `runner.call`; it only gets a pending row `src/toolscout/runner.py:34`.
- A pending call is claimed once, by one conditional UPDATE. A custom store must keep that atomic `src/toolscout/state.py:69`.
- An approved write runs only if the code hashes equal those stored when it was asked for `src/toolscout/runner.py#_fingerprint`.
- The worker hashes and runs the same bytes of the tool's own file `src/toolscout/worker.py:27`.
- The worker's import roots match the scanner's `src/toolscout/worker.py:32`.
- A call can be read back only by the user who asked. Unidentified callers all count as one, so the call id is their only separation `src/toolscout/runner.py:91`.
- A concurrency place is always released `src/toolscout/limits.py:110`.
- If the counter or a per-caller limit function fails, the request is refused `src/toolscout/limits.py:79`.
- Each middleware may call `proceed()` once, and sees a copy of the arguments `src/toolscout/middleware.py:45`.

## Watch out for

- The worker is not a sandbox. Tool code has the server user's files and network `src/toolscout/worker.py:1`.
- ToolScout's own token and signing secret are removed from tool code's environment. Model API keys are not, unless named in `run.hide_env` `src/toolscout/runner.py:160`.
- A token variable named with `mount(token_env=...)` is not removed either, so tool code can read it. Only the name in `server.token_env` is hidden `src/toolscout/web.py:37` `src/toolscout/runner.py:160`.
- Large results in Hindi, Chinese or other non-ASCII text are refused too early, at about two thirds of `run.max_result_chars`, because the size check counts escaped bytes `src/toolscout/runner.py:129` `src/toolscout/worker.py:68`.
- A call can stay `running` for ever if a database write fails at the wrong moment or the process is killed `src/toolscout/runner.py:58`.
- Nothing removes old calls or audit rows `src/toolscout/state.py#SqliteStore`.
- `failed` can mean the work was partly done, for example after a timeout `src/toolscout/runner.py:123`.
- Limits apply only to HTTP requests that pass ToolScout's guard. Local stdio is unlimited `src/toolscout/server.py:63`.
- `approver_must_differ` compares a typed name with the asker's id; nobody proves who they are `src/toolscout/runner.py:53`.

## Configuration

`run.*`, `limits.*`, `middleware.use`, `storage.state`, `storage.directory`,
`approval.approver_must_differ`, `server.token_env`, `auth.secret_env`

## Changing it safely

Covered by `tests/test_limits.py`, `tests/test_reliability.py`,
`tests/test_toolscout.py` and `tests/test_use_cases.py`. A change to the store's
methods also affects anyone using `storage.state`; the contract is in
`docs/guides/custom-backends.md`.
