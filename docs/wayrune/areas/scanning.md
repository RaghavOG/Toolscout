---
kind: area
id: scanning
title: Scanning and effect detection
summary: Finds @tool functions by parsing source, hashes their code, and works out whether they write, delete, start processes or use the network.
keywords: [scan, sync, decorator, "@tool", static analysis, AST, effects, writes, delete, SQL, dangerous, code hash, dependencies, schema, candidates, Caller]
sources:
  - src/toolscout/scanner.py
  - src/toolscout/effects.py
  - src/toolscout/sdk.py
  - tests/test_effects.py
---

# Scanning and effect detection

Reads a project's Python files without importing or running them. It finds the
functions marked `@tool`, builds the parameter schema an agent sees, fingerprints
the code, and infers what each function can touch. The result feeds the tool
list; see [approvals](approvals.md).

## Where to start

- `src/toolscout/scanner.py#scan` the entry point: what counts as a tool, and what is refused.
- `src/toolscout/effects.py#Project` follows calls through the project and collects effect kinds.
- `src/toolscout/sdk.py` the public types a user's code imports: `tool`, `Caller`, `ToolRequest`, `Refused`.

## How it is reached

- `src/toolscout/registry.py#sync` runs the scan for the CLI, the review page and the readiness check.
- `src/toolscout/cli.py` calls `effects.candidates` to suggest unmarked functions, and `effects.render` to print a call tree.
- `src/toolscout/worker.py#run` reuses `scanner.code_hash` and `scanner.source_roots` before it runs a tool.

## What it depends on

Only the project's source files. The list of effect names lives in
`src/toolscout/config.py`.

## Rules that must hold

- Scanning only parses source. It never imports project code `src/toolscout/scanner.py:91`.
- `code_hash` gives the same digest on every supported Python version, or every approval breaks. A test pins one digest `src/toolscout/scanner.py#_canonical` `tests/test_effects.py:178`.
- A tool is a top-level function whose name is bound once in its file, so the reviewed function is the one that runs `src/toolscout/scanner.py:103`.
- `@tool` settings are literals. Any `writes=` or `dangerous=` value other than a literal `False` counts as true `src/toolscout/scanner.py:227`.
- The `Caller` parameter never appears in the agent's schema `src/toolscout/scanner.py:256`.
- SQL is a read only when every value it can hold is a literal judged read-only `src/toolscout/effects.py:495`.
- Each effect kind emitted here is also listed in `config.EFFECTS`, and the default of `approval.effects` repeats `CHANGES` by hand `src/toolscout/effects.py:26` `src/toolscout/config.py:29`.

## Limits a reader will not see

- File reads have no effect kind, so a tool that reads any file shows no effects `src/toolscout/effects.py:507`.
- Changes made by module-level code are shown to the reviewer as a note. They do not make the tool wait `src/toolscout/effects.py:204` `src/toolscout/review.py:102`.
- Method calls are matched by name to every project class, except common names such as `get`, `replace` and `append`. A project method with one of those names is not followed, so a `get()` that deletes a file is missed `src/toolscout/effects.py:62`.
- Module-level changes inside class bodies, decorators and default arguments are not reported at all `src/toolscout/scanner.py:61`.

These writes are judged to be reads, so they run without waiting:

- SQL with a quoted `--`, such as `SELECT '--'; DELETE FROM a`. Comments are removed without respecting quotes `src/toolscout/effects.py:531`.
- A pragma that sets a value in brackets, such as `PRAGMA user_version(5)` `src/toolscout/effects.py:539`.
- `execute(build("SELECT 1"))`, whatever SQL the project's `build` returns. Any call around a literal is unwrapped `src/toolscout/effects.py:498`.

## Configuration

`scan.exclude`, `approval.effects`, `approval.trusted`, `approval.dangerous`

## Changing it safely

Covered by `tests/test_effects.py` and `tests/test_toolscout.py`. A change to
hashing sends every user's tools back to review. A change to effect detection
changes which calls wait for a person, so check
[tool-approval](../flows/tool-approval.md) too.
