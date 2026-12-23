---
kind: data
id: tool-list
title: Tool list (toolscout.tools.json)
summary: The committed list of tools with their status, schema, effects and code hashes; the source of truth for approval.
keywords: [toolscout.tools.json, manifest, tool list, status, approved, pending, blocked, hash, dependencies]
sources:
  - src/toolscout/registry.py
---

# Tool list (toolscout.tools.json)

One entry per tool: its status, description, parameters, detected effects,
whether calls wait, roles, and the hashes of its file and the project files it
imports. Defined in `src/toolscout/registry.py#sync`. It sits in the root of the
user's project.

## Who writes it

- `toolscout sync` and every load of the review page `src/toolscout/registry.py#sync` `src/toolscout/review.py:93`.
- `toolscout allow` and `block`, and the page's buttons `src/toolscout/registry.py#set_status`.
- Benchmark scripts, which approve their own generated tools `benchmarks/real/load.py:56`.

## Who reads it

- Search, from memory, reloading when the file's stamp changes `src/toolscout/index.py#_catalog`.
- `load_tool`, `call_tool` and call approval, every time `src/toolscout/registry.py#usable`.
- The readiness check `src/toolscout/readiness.py:82`.

## Rules that must hold

- It is replaced as a whole file, never edited in place. Search relies on this to notice changes `src/toolscout/registry.py#save` `src/toolscout/index.py#_stamp`.
- Hashes are the same on every supported Python version `src/toolscout/scanner.py#_canonical`.
- There is no lock between processes, so two commands at once can lose a change `src/toolscout/registry.py:86`.
