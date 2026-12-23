# Index

Generated from the frontmatter of the docs below. Match the requirement to a
row, read that doc, then open the source files it points to. The source is
authoritative: where a doc and the code disagree, trust the code.

Start with [SYSTEM.md](SYSTEM.md) for the overall shape,
[DEVELOPMENT.md](DEVELOPMENT.md) to build and test, and
[UNKNOWNS.md](UNKNOWNS.md) for what is not understood.

## Areas

| If the requirement mentions | Read | What it covers |
|---|---|---|
| approve, allow, block, pending, review page, manifest, tool list, roles, permissions, trusted, dangerous, remote, fingerprint, arguments | [Tool list, approval rules and review page](areas/approvals.md) | Keeps the approved tool list, decides which calls must wait, checks roles and arguments, and serves the local review page. |
| benchmark, accuracy, tokens, latency, memory, measure, results, Qdrant, Pinecone, OpenAI cost, published numbers | [Benchmarks](areas/benchmarks.md) | Hand-run scripts behind the published accuracy, speed, memory and token figures; most of them cost money to run. |
| config, settings, toolscout.toml, command, CLI, init, connect, sync, check, readiness, plugin, env file, defaults, Claude Code, Cursor | [Configuration and command line](areas/config-cli.md) | Loads toolscout.toml, provides the toolscout commands, and checks whether a project is ready for production. |
| docs, website, MkDocs, GitHub Pages, CI, release, PyPI, TestPyPI, version, wheel, Docker, workflow, README, security policy, changelog | [Docs site, packaging and CI](areas/docs-delivery.md) | The documentation website, the Python package, and the GitHub workflows that test, publish docs and release. |
| example, sample, starter, FastAPI, demo, shop, use case, refund, billing, reports, fixture | [Example projects](areas/examples.md) | Three sample projects; two are printed in the docs, and two are run by the tests. |
| run, call, worker, subprocess, timeout, pending call, approve, deny, audit log, rate limit, concurrency, middleware, result too large, environment, secrets, SQLite | [Running calls, state and limits](areas/execution.md) | Runs reads in a worker process, holds writes until a person approves them, and applies rate limits and middleware. |
| scan, sync, decorator, @tool, static analysis, AST, effects, writes, delete, SQL, dangerous, code hash, dependencies, schema, candidates, Caller | [Scanning and effect detection](areas/scanning.md) | Finds @tool functions by parsing source, hashes their code, and works out whether they write, delete, start processes or use the network. |
| search, ranking, relevance, embeddings, vectors, BM25, keywords, rerank, examples, OpenAI, fastembed, numpy, cache, slow search, wrong tool | [Tool search](areas/search.md) | Ranks approved tools for a request with embeddings, keywords or a custom backend, and optional reranking. |
| MCP, server, HTTP, stdio, FastAPI, mount, login, authentication, token, JWT, API key, revoke, origin, 401, 403, health, search_tools, load_tool, call_tool, get_call | [MCP server, HTTP guard and login](areas/server.md) | Offers four MCP tools over stdio or HTTP, and decides who is calling before anything else happens. |

## Flows

| If the requirement mentions | Read | What it covers |
|---|---|---|
| approve call, deny, pending, waiting call, get_call, write, stuck running, failed, revoked, code changed, approver | [Approving a waiting call](flows/call-approval.md) | How a person approves or denies a write an agent asked for, and how the agent gets the outcome. |
| approve tool, sync, allow, review, pending, changed code, needs approval again, new tool, blocked | [Approving a tool](flows/tool-approval.md) | From a marked function to an approved tool an agent can find, and what sends it back to review. |
| call_tool, run tool, execute, worker, login, limit, middleware, refused, timeout, audit, result | [Calling a tool](flows/tool-call.md) | Every check between an agent's call_tool request and its result, and where a write stops to wait. |
| search_tools, find tool, ranking, embeddings, fallback, keywords, rerank, warm up, slow search, no results | [Searching for a tool](flows/tool-search.md) | How an agent's search_tools request is checked, ranked and answered, with every fallback. |

## Data

| If the requirement mentions | Read | What it covers |
|---|---|---|
| index.db, vectors, embeddings, examples.json, tool_vectors, cache, rebuild, embedding cost | [Search index (index.db and examples.json)](data/search-index.md) | Stored tool vectors and model-written example requests; both can be deleted and rebuilt. |
| state.db, SQLite, calls, audit, revoked, pending, running, done, failed, denied, expiry, retention, custom store | [Calls, audit log and revocations (state.db)](data/state.md) | The SQLite file holding waiting and finished calls, the audit log, and revoked users and tokens. |
| toolscout.tools.json, manifest, tool list, status, approved, pending, blocked, hash, dependencies | [Tool list (toolscout.tools.json)](data/tool-list.md) | The committed list of tools with their status, schema, effects and code hashes; the source of truth for approval. |
