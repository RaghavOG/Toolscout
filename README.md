# ToolScout

[![PyPI](https://img.shields.io/pypi/v/toolscout)](https://pypi.org/project/toolscout/)
[![Python](https://img.shields.io/pypi/pyversions/toolscout)](https://pypi.org/project/toolscout/)
[![CI](https://github.com/RaghavOG/Toolscout/actions/workflows/ci.yml/badge.svg)](https://github.com/RaghavOG/Toolscout/actions/workflows/ci.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](https://github.com/RaghavOG/Toolscout/blob/main/LICENSE)

**[PyPI](https://pypi.org/project/toolscout/)** · **[Documentation](https://raghavog.github.io/Toolscout/)** ·
**[Source](https://github.com/RaghavOG/Toolscout)** · **[Issues](https://github.com/RaghavOG/Toolscout/issues)**

```powershell
pip install toolscout
```

Turn approved Python functions into agent tools, found by search over one MCP server.

An agent given hundreds of tools gets slower, costlier and more confused, and the OpenAI API refuses more than 128.
ToolScout gives the agent four tools instead: **search, load, call, check a call**. Behind them can be any number
of your own functions, each one approved by a person, run in its own process, and held for approval when it
changes data.

```python
from toolscout import Caller, tool

@tool
def get_order(order_id: str) -> dict:
    """Look up one order by its id."""

@tool(writes=True, roles=["support"], examples=["customer was charged twice"])
def refund_order(order_id: str, caller: Caller) -> dict:
    """Refund a paid order."""
```

## In short

"Agents break down when you hand them hundreds of tools. ToolScout reads your Python code without running it,
lets you approve which functions agents may use, and gives the agent a search tool to find the right one when it
needs it. Anything that changes data waits for a human, and your app's own login decides who may do what."

## Numbers

Measured on ToolScout 0.3.1 with OpenAI `gpt-4o-mini` and `text-embedding-3-small`, using real function names and
docstrings from the Python standard library. One machine, mostly one run
([method and limits](https://raghavog.github.io/Toolscout/benchmarks/)).

**Context the agent reads before you say anything**

| Setup | Prompt tokens |
|---|---|
| ToolScout's four tools, any number behind them | **189** |
| All 100 tools loaded | 7,742 |
| All 128 tools loaded | 10,235 |
| 129 tools or more | refused by the OpenAI API |

**A real agent doing real requests**

| Setup | Right tool called | Tokens per task | Time (p50) |
|---|---|---|---|
| All tools loaded, 100 tools | 75.6% | 7,841 | 1.6 s |
| ToolScout, 100 tools | **91.1%** | **1,215** | 3.9 s |
| ToolScout, 1,000 tools, plain requests | **81%** | 1,124 | 3.9 s |
| ToolScout, 1,000 tools, vague requests | 28% | 1,797 | 4.2 s |

**Search: right tool in the top 5, out of 1,000**

| Search | Plain | Vague | Time (p50) |
|---|---|---|---|
| Keywords only | 88.5% | 16% | ~20 ms |
| Vectors | 94.5% | 51.5% | ~310 ms |
| Vectors + example requests | **98.5%** | **66%** | ~310 ms |
| Vectors + examples + reranking | 99.5% | 67.5% | ~1.5 s |

*Plain* requests reuse the documentation's words. *Vague* ones describe the problem in other words, and are still
the weak spot. ToolScout saves tokens but takes longer per task, because the agent searches before it calls.

**[See how it all works, with diagrams](https://raghavog.github.io/Toolscout/how-it-works/)**

## Try it

Needs Python 3.12 or newer.

```powershell
pip install toolscout
toolscout init --sample
toolscout sync
toolscout review
toolscout connect
```

That writes two sample tools, finds them, opens a page where you approve them, and prints the settings that connect
Claude Code, Claude Desktop or Cursor. Ask the agent to save a note: the call appears on the review page, waiting
for you.

If your computer blocks new `.exe` files, use `python -m toolscout.cli` instead of `toolscout`.

Extras: `pip install "toolscout[fast]"` for faster vector search, `"toolscout[local]"` for embeddings on your own machine.

## Documentation

**Full documentation: https://raghavog.github.io/Toolscout/** (source in [`docs/`](https://github.com/RaghavOG/Toolscout/tree/main/docs); build it locally
with `mkdocs serve`).

| Start here | For |
|---|---|
| [Quickstart](https://raghavog.github.io/Toolscout/getting-started/quickstart/) | Mark, approve, search and call a tool in five minutes |
| [Add it to a FastAPI app](https://raghavog.github.io/Toolscout/getting-started/fastapi-app/) | A real app with its own login ([starter project](https://github.com/RaghavOG/Toolscout/blob/main/examples/starter/README.md)) |
| [Use cases](https://raghavog.github.io/Toolscout/use-cases/) | Six use cases with tested code, and when not to use it |
| [System design](https://raghavog.github.io/Toolscout/concepts/system-design/) | Every feature: how it was built, and why |
| [Architecture](https://raghavog.github.io/Toolscout/concepts/architecture/) | The components and the request pipeline |
| [Who may connect](https://raghavog.github.io/Toolscout/guides/authentication/) | Your own login, API keys, signed tokens, roles |
| [Configuration](https://raghavog.github.io/Toolscout/reference/configuration/) | Every setting |
| [Going to production](https://raghavog.github.io/Toolscout/guides/production/) | HTTPS, secrets, processes, monitoring, CI |
| [Security model](https://github.com/RaghavOG/Toolscout/blob/main/SECURITY.md) | What it protects against, and what it does not |

## Three ways to serve it

```python
# 1. Inside your FastAPI or Starlette app, with your own login
import toolscout
toolscout.mount(app, root=".", path="/mcp", authenticate=my_login)

# 2. On a FastMCP server you already have
toolscout.register(mcp, root=".", prefix="shop_")
```

```powershell
# 3. On its own: stdio for a local agent, or HTTP
toolscout mcp
toolscout mcp --transport http
```

Clients of a mounted route connect to `http://host:port/mcp/` (with the trailing slash).

## What you choose, and what is built in

| | Built in | Or your own |
|---|---|---|
| Who is calling | No login, one shared token, signed tokens (JWT), API keys, a gateway header | `authenticate(request)` function |
| Who may use a tool | `@tool(roles=[...])` | Checks inside the tool using `Caller` |
| Limits | Per minute, per day, at once, request size | Per-caller limits, shared counting (e.g. Redis) |
| Extra checks | | Middleware around every request |
| Search | Keywords, local or OpenAI embeddings, model rerank, example requests | Your embeddings, reranker, search engine or vector database |
| Calls and audit log | SQLite | Your own store (e.g. Postgres) |

## What happens when code changes (run `sync`)

| Change | Result |
|---|---|
| Comments, layout | Nothing |
| Description only | Approval kept, re-indexed |
| Code, parameters, settings, or an imported project file | Back to review |
| Deleted or renamed | Removed |
| File cannot be parsed | Kept but disabled |

`sync --check` writes nothing and fails if the list is out of date (for CI).

## Tools that change data

Approve them on the review page (`toolscout review`) or from the command line:

```powershell
toolscout --root <project> pending
toolscout --root <project> approve <call_id> --by <your name>
toolscout --root <project> log
```

A tool with a detected change (database or file write, delete, process, network write, a library call that sounds like a write, shared state, `eval`) waits
for approval even without `writes=True`. The detection reads source code only and errs towards false alarms; list
a false alarm under `[approval] trusted`. `scan` lists functions that could become tools, and `show` prints one's
call tree with what it touches.

## Limits today

- Change detection follows static imports of project files. Dynamic imports, data files and installed libraries
  are not tracked. Write detection is a heuristic, not proof.
- Only top-level functions, with `str`, `int`, `float`, `bool`, `list`, `dict` (optionally `| None`) parameters.
  Wrap class methods in a top-level function.
- Tools are not sandboxed, and no independent security review has been done.

## Test on Linux

`docker build -f Dockerfile.test .` runs the tests and installs the built package.

## Licence

MIT. See [LICENSE](https://github.com/RaghavOG/Toolscout/blob/main/LICENSE).

<!-- wayrune:begin hash=9353b29d585ec02c -->
## How this codebase works

[docs/wayrune/INDEX.md](docs/wayrune/INDEX.md) lists the areas, runtime
flows and data stores, with links to the source behind each.
[UNKNOWNS.md](docs/wayrune/UNKNOWNS.md) lists what is not understood yet.
<!-- wayrune:end -->

## Keywords

Model Context Protocol (MCP) server, AI agent tools, LLM tool calling, function calling, tool search, tool retrieval,
too many tools, context window and token cost, human-in-the-loop approval, agent guardrails, static analysis (AST),
FastAPI, FastMCP, Claude Code, Claude Desktop, Cursor, Python.
