---
kind: system
id: system
title: ToolScout
summary: A Python package that lets AI agents search for and call approved functions of a project through one MCP server.
---

# ToolScout

A developer marks functions with `@tool`. ToolScout finds them without running
the code, a person approves them, and agents then search for and call them
through four MCP tools instead of loading every tool at once. Calls that change
something wait for a person.

## Parts

1. [Scanning](areas/scanning.md) reads the code and works out what each function can touch.
2. [Approvals](areas/approvals.md) keeps the [tool list](data/tool-list.md), the rules for using a tool, and the review page.
3. [Search](areas/search.md) ranks approved tools, using its [index](data/search-index.md).
4. [Server](areas/server.md) offers the MCP tools and identifies the caller.
5. [Execution](areas/execution.md) runs calls, holds writes, applies limits, and records them in [state.db](data/state.md).
6. [Configuration and command line](areas/config-cli.md) is used by all of them.

Around the package: [examples](areas/examples.md), [benchmarks](areas/benchmarks.md),
and [docs, packaging and CI](areas/docs-delivery.md).

The main paths through these parts:

- [Approving a tool](flows/tool-approval.md)
- [Searching for a tool](flows/tool-search.md)
- [Calling a tool](flows/tool-call.md)
- [Approving a waiting call](flows/call-approval.md)

## Entry points

- The `toolscout` command `src/toolscout/cli.py#main`.
- The MCP server, over stdio or HTTP `src/toolscout/server.py#register`.
- `toolscout.mount(app)` in a FastAPI or Starlette app `src/toolscout/web.py#mount`.
- The review page, on this computer only `src/toolscout/review.py#run`.
- The worker process started for each call `src/toolscout/worker.py#main`.

## External systems

- An OpenAI-compatible server or a local fastembed model, used by [search](areas/search.md) only when configured `src/toolscout/embeddings.py`.
- `module:function` plugins for login, search, embeddings, reranking, limits, state and middleware `src/toolscout/config.py#plugin`.
- Qdrant and Pinecone, used by [benchmarks](areas/benchmarks.md) only `benchmarks/real/services.py`.
- PyPI, TestPyPI and GitHub Pages, used by the [workflows](areas/docs-delivery.md) `.github/workflows/release.yml`.
