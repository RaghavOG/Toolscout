---
kind: unknowns
id: unknowns
title: What is not known yet
summary: Questions that need a test run, a decision by the owner, or a look outside this repository, and the files nobody read.
---

# What is not known yet

Known faults are not listed here; they are under "Watch out for" in each area.

## Needs a decision by the owner

- Should dangerous tools be offered on your own server with `register()`? The guard that would hide them is not there, and the docs say they are never offered over HTTP. Next check: decide, then change `src/toolscout/server.py#_guarded` or `docs/guides/dangerous-tools.md`.
- Is `approver_must_differ` meant as a real control? The approver's name is typed freely and nobody proves it. Next check: decide, then say so in `docs/guides/approving-calls.md`.
- How long should calls and audit rows be kept? Nothing removes them, and calls hold arguments and results. Next check: decide on a retention rule for `src/toolscout/state.py`.
- Should changes made by module-level code make a tool wait? They are only shown as a note, and they happen on every call because each call starts a new process. Next check: decide, then see `src/toolscout/registry.py#sync`.
- Should `toolscout check` also try the custom store, middleware and limit functions? It can pass today when the server will not start. Next check: `src/toolscout/readiness.py#check`.
- Should a custom search backend see tools the caller may not use? It receives the text of all approved tools. Next check: `src/toolscout/index.py#_custom_ranking`.

## Needs a test run

- Does stopping the review page during a call leave it `running`, and does the function finish anyway? Next check: approve a slow writing tool in the browser, press Ctrl+C, and read the call's status.
- What happens when an HTTP client disconnects during a call? The function may run on with nobody to receive the result. Next check: call a slow tool and drop the connection.
- What does the client see when `state.db` is locked during a signed-token check? The guard does not catch that error. Next check: lock the file and send a signed request to `src/toolscout/web.py#_Guard`.
- On Windows, can replacing the tool list fail while a server is reading it? Next check: run `toolscout sync` in a loop against a busy server; see `src/toolscout/registry.py#save`.
- Does the server keep an old ranking if it searches between an approval and the writing of new examples? Next check: use a slow examples provider and search during `toolscout allow`; see `src/toolscout/index.py#_catalog`.
- Does the starter example still print what its page shows? No test runs it. Next check: follow `examples/starter/README.md`.
- Does the SQL hidden behind a quoted `--` really run? It depends on the database driver; Python's own sqlite3 is expected to refuse two statements. Next check: try it with each driver ToolScout's users rely on.
- Can a project file named like a standard module, such as `json.py`, load inside the worker before its hash check? Next check: add one to a test project and call a tool; see `src/toolscout/runner.py:119`.

## Outside this repository

- Are the PyPI and TestPyPI publishers, the GitHub environments and the Pages source set up? A release or a docs deploy fails without them. Next check: the settings listed in `docs/project/releasing.md`.
- Where did the v4 sync times for 100 and 500 tools and the v7 timing trials come from? No script here produces them. Next check: ask the author.

## Not read

- The benchmark data files were listed as generated and not read one by one: `benchmarks/examples_v1.json`, `benchmarks/real/queries.json`, `benchmarks/real/queries_hard.json` and everything in `benchmarks/real/results/`, apart from a few looked at to check a figure. Next check: open the file named in the report you are checking.
- `.gitignore`, `.env.example` and `LICENSE` were listed as shared files. Next check: open them when needed.
- FastMCP and the MCP library were read only in parts, so the path between the HTTP body and ToolScout's functions was not followed. Next check: the installed `fastmcp` package.
