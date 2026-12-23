---
kind: area
id: approvals
title: Tool list, approval rules and review page
summary: Keeps the approved tool list, decides which calls must wait, checks roles and arguments, and serves the local review page.
keywords: [approve, allow, block, pending, review page, manifest, tool list, roles, permissions, trusted, dangerous, remote, fingerprint, arguments]
sources:
  - src/toolscout/registry.py
  - src/toolscout/review.py
  - tests/test_toolscout.py
---

# Tool list, approval rules and review page

Owns `toolscout.tools.json` ([tool-list](../data/tool-list.md)). It merges each
scan into the list, resets approval when code changes, and holds the checks that
search, the server and the runner all use before a tool is shown or run.

## Where to start

- `src/toolscout/registry.py#sync` how a scan becomes entries, and when approval is lost.
- `src/toolscout/registry.py#usable` the check every call passes through.
- `src/toolscout/review.py#server` the review page and its request checks.

## How it is reached

- `toolscout sync`, `toolscout allow` and `toolscout review` in `src/toolscout/cli.py`.
- `src/toolscout/server.py` filters what an agent may see with `may_use` and `reachable`.
- `src/toolscout/runner.py#call` and `src/toolscout/runner.py#approve` use `usable`.
- The review page answers `GET /` and `POST /` on this computer only `src/toolscout/review.py:195`.

## What it depends on

[Scanning](scanning.md) for entries, [search](search.md) to prepare approved
tools `src/toolscout/review.py:60`, and [execution](execution.md) to run or deny
waiting calls `src/toolscout/review.py#decide_call`.

## Rules that must hold

- New tools start pending. Any change to an entry except its description resets an approved tool; a blocked tool stays blocked `src/toolscout/registry.py:57`.
- A tool is usable only while its file and every recorded dependency still match their hashes `src/toolscout/registry.py#approved`.
- A call waits when the tool declares `writes`, is dangerous, or has an effect in `approval.effects` and is not trusted. Trust never overrides `writes=True` or dangerous `src/toolscout/registry.py:46`.
- A tool with roles or a `Caller` parameter is closed to unidentified callers `src/toolscout/registry.py#may_use`.
- A forbidden tool and a missing one give the same message `src/toolscout/registry.py:97`.
- The page approves a tool only if its fingerprint matches the one displayed; blocking skips that check `src/toolscout/review.py:55`.
- The page binds to 127.0.0.1 and needs a random token and an exact Host on every request `src/toolscout/review.py:162` `src/toolscout/review.py:218`.
- The list is replaced as a whole file, so readers never see half of it `src/toolscout/registry.py#save`.

## Watch out for

- Every render of the review page runs a full sync, so opening it can reset approvals `src/toolscout/review.py:93`.
- `writes` is fixed at sync time, while `approval.dangerous` and `approval.remote_dangerous` are read live `src/toolscout/registry.py:49` `src/toolscout/registry.py:121`.
- Imports that match no project file are not recorded. A new project file with the same name as an installed library runs in its place, without review, until the next sync `src/toolscout/scanner.py:180` `src/toolscout/worker.py:38`.
- Approving a tool records no name, time or audit row `src/toolscout/registry.py#set_status`.
- The approver name on the page is free text, not a login `src/toolscout/review.py:86`.

## Configuration

`scan.exclude`, `approval.effects`, `approval.trusted`, `approval.dangerous`,
`approval.remote_dangerous`

## Changing it safely

Covered by `tests/test_toolscout.py`, `tests/test_auth.py` (roles) and
`tests/test_use_cases.py` (the page's waiting calls). A new rule here must hold in
search, `load_tool`, `call_tool` and approval, which all call these functions.
