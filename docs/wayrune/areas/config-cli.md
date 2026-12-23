---
kind: area
id: config-cli
title: Configuration and command line
summary: Loads toolscout.toml, provides the toolscout commands, and checks whether a project is ready for production.
keywords: [config, settings, toolscout.toml, command, CLI, init, connect, sync, check, readiness, plugin, env file, defaults, Claude Code, Cursor]
sources:
  - src/toolscout/cli.py
  - src/toolscout/config.py
  - src/toolscout/readiness.py
  - src/toolscout/__init__.py
  - src/toolscout/py.typed
  - tests/test_config.py
---

# Configuration and command line

Every other area reads its settings through this one. It also holds the
`toolscout` command, the package's public imports and the production check.

## Where to start

- `src/toolscout/config.py#load` defaults, types, and the refusal of unknown keys.
- `src/toolscout/cli.py#main` every command.
- `src/toolscout/readiness.py#check` what `toolscout check` reports.

## How it is reached

- The `toolscout` command declared in `pyproject.toml`.
- `config.load`, `config.plugin`, `config.directory` and `config.read_env_file` from every other area.
- `src/toolscout/__init__.py` for the public names.

## What it depends on

The commands call [approvals](approvals.md), [search](search.md),
[execution](execution.md), [scanning](scanning.md) and [server](server.md). The
settings themselves depend on nothing else.

## Rules that must hold

- Unknown sections, keys, types and effect names are refused `src/toolscout/config.py#load` `tests/test_config.py:36`.
- `init` never overwrites a file, and its template with the comments removed equals the defaults `src/toolscout/cli.py:94` `tests/test_config.py:47`.
- `config` prints whether a key variable is set, never its value `src/toolscout/cli.py#_show_config`.
- `token create` prints only the token, and tokens are never stored `src/toolscout/cli.py#_token`.
- `check` exits 1 when it finds a problem `src/toolscout/cli.py:169`.

## Watch out for

- `toolscout.toml` is trusted like code: a `module:function` value is imported from the project `src/toolscout/config.py#plugin`.
- `check` does not try `storage.state`, `middleware.use`, `limits.backend` or `limits.per_caller`, so it can pass when the server will not start `src/toolscout/readiness.py`.
- `check` repeats the 32-character secret minimum instead of using the one in `src/toolscout/auth.py` `src/toolscout/readiness.py:47`.

## Configuration

All sections: `scan`, `approval`, `run`, `storage`, `auth`, `limits`,
`middleware`, `server`, `search`, `embeddings`, `rerank`, `examples`.

## Changing it safely

Covered by `tests/test_config.py`. A new setting needs the default, the `init`
template and the hand-written table in `docs/reference/configuration.md`; only the
first two are compared by a test.
