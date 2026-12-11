# Installation

ToolScout needs **Python 3.12 or newer**. Install it into the **same virtual environment as your project**, so
your tools can import your project's own libraries.

!!! note "Not on PyPI yet"
    Until the first PyPI release, install from a copy of the repository (a folder on your machine) or from Git.

## Install

=== "Windows (PowerShell)"

    ```powershell
    cd C:\path\to\your\project
    .\.venv\Scripts\python.exe -m pip install -e "C:\path\to\toolscout[fast]"
    ```

=== "macOS / Linux"

    ```bash
    cd /path/to/your/project
    .venv/bin/python -m pip install -e "/path/to/toolscout[fast]"
    ```

=== "From Git"

    ```bash
    python -m pip install "toolscout[fast] @ git+https://github.com/RaghavOG/Toolscout.git"
    ```

Check it works:

```powershell
python -m toolscout.cli --help
```

!!! tip "Use `python -m toolscout.cli`"
    Installing also creates a `toolscout` command. Some Windows machines block new `.exe` files with Application
    Control; `python -m toolscout.cli` always works. The docs write `toolscout` for short.

## Extras

| Extra | Adds | Install when |
|---|---|---|
| `fast` | numpy | You use vector search with a few hundred tools or more: comparing is ~20× faster and uses less memory |
| `local` | fastembed | You want embeddings on your own machine instead of an API. Downloads a model on first use |
| `dev` | pytest, fastapi, ruff, numpy | You are working on ToolScout itself |

Combine them: `"toolscout[fast,local]"`.

ToolScout's own dependencies are small: `fastmcp` (the MCP server), `pyjwt` (signed tokens) and `starlette`
(the HTTP route). It does not need FastAPI unless your app uses it.

## If your tools run in another environment

ToolScout runs each tool call in a new Python process. By default that is the same interpreter ToolScout runs in.
If your project's code needs a different one, point to it and install ToolScout there too:

```toml title="toolscout.toml"
[run]
python = ".venv/Scripts/python.exe"
```

## Files to commit

| Commit | Ignore |
|---|---|
| `toolscout.toml` (settings) | `.toolscout/` (caches, call database) |
| `toolscout.tools.json` (the tools and their approval) | `.env` (keys) |

```gitignore title=".gitignore"
.toolscout/
.env
```

## Next

[:octicons-arrow-right-24: Quickstart](quickstart.md): mark, approve, search and call your first tool.
