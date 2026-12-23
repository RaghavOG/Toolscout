<!-- wayrune:begin hash=81da1e1b9c684ae0 -->
## Finding your way around this repository

Someone has already read this code and written down how it works. For any
question or change here, **your first step is to read the doc that matches it
in the tables below, before any search.** That holds even when you could guess
a file name to search for: the docs hold what a search does not show, such as
which other places enforce the same rule, what breaks when it changes, and
which tests cover it.

1. Read the matching doc. For a change, read its area and any flow it is part of.
2. Open the source files the doc cites. The source is authoritative: where a
   doc and the code disagree, trust the code and mention the difference.
3. Search for what is still missing. If nothing matched, check
   [UNKNOWNS.md](docs/wayrune/UNKNOWNS.md) first.

### Areas

| If the requirement mentions | Read | What it covers |
|---|---|---|
| approve, allow, block, pending, review page, manifest, tool list, roles, permissions, trusted, dangerous, remote, fingerprint, arguments | [Tool list, approval rules and review page](docs/wayrune/areas/approvals.md) | Keeps the approved tool list, decides which calls must wait, checks roles and arguments, and serves the local review page. |
| benchmark, accuracy, tokens, latency, memory, measure, results, Qdrant, Pinecone, OpenAI cost, published numbers | [Benchmarks](docs/wayrune/areas/benchmarks.md) | Hand-run scripts behind the published accuracy, speed, memory and token figures; most of them cost money to run. |
| config, settings, toolscout.toml, command, CLI, init, connect, sync, check, readiness, plugin, env file, defaults, Claude Code, Cursor | [Configuration and command line](docs/wayrune/areas/config-cli.md) | Loads toolscout.toml, provides the toolscout commands, and checks whether a project is ready for production. |
| docs, website, MkDocs, GitHub Pages, CI, release, PyPI, TestPyPI, version, wheel, Docker, workflow, README, security policy, changelog | [Docs site, packaging and CI](docs/wayrune/areas/docs-delivery.md) | The documentation website, the Python package, and the GitHub workflows that test, publish docs and release. |
| example, sample, starter, FastAPI, demo, shop, use case, refund, billing, reports, fixture | [Example projects](docs/wayrune/areas/examples.md) | Three sample projects; two are printed in the docs, and two are run by the tests. |
| run, call, worker, subprocess, timeout, pending call, approve, deny, audit log, rate limit, concurrency, middleware, result too large, environment, secrets, SQLite | [Running calls, state and limits](docs/wayrune/areas/execution.md) | Runs reads in a worker process, holds writes until a person approves them, and applies rate limits and middleware. |
| scan, sync, decorator, @tool, static analysis, AST, effects, writes, delete, SQL, dangerous, code hash, dependencies, schema, candidates, Caller | [Scanning and effect detection](docs/wayrune/areas/scanning.md) | Finds @tool functions by parsing source, hashes their code, and works out whether they write, delete, start processes or use the network. |
| search, ranking, relevance, embeddings, vectors, BM25, keywords, rerank, examples, OpenAI, fastembed, numpy, cache, slow search, wrong tool | [Tool search](docs/wayrune/areas/search.md) | Ranks approved tools for a request with embeddings, keywords or a custom backend, and optional reranking. |
| MCP, server, HTTP, stdio, FastAPI, mount, login, authentication, token, JWT, API key, revoke, origin, 401, 403, health, search_tools, load_tool, call_tool, get_call | [MCP server, HTTP guard and login](docs/wayrune/areas/server.md) | Offers four MCP tools over stdio or HTTP, and decides who is calling before anything else happens. |

### Flows

| If the requirement mentions | Read | What it covers |
|---|---|---|
| approve call, deny, pending, waiting call, get_call, write, stuck running, failed, revoked, code changed, approver | [Approving a waiting call](docs/wayrune/flows/call-approval.md) | How a person approves or denies a write an agent asked for, and how the agent gets the outcome. |
| approve tool, sync, allow, review, pending, changed code, needs approval again, new tool, blocked | [Approving a tool](docs/wayrune/flows/tool-approval.md) | From a marked function to an approved tool an agent can find, and what sends it back to review. |
| call_tool, run tool, execute, worker, login, limit, middleware, refused, timeout, audit, result | [Calling a tool](docs/wayrune/flows/tool-call.md) | Every check between an agent's call_tool request and its result, and where a write stops to wait. |
| search_tools, find tool, ranking, embeddings, fallback, keywords, rerank, warm up, slow search, no results | [Searching for a tool](docs/wayrune/flows/tool-search.md) | How an agent's search_tools request is checked, ranked and answered, with every fallback. |

### Data

| If the requirement mentions | Read | What it covers |
|---|---|---|
| index.db, vectors, embeddings, examples.json, tool_vectors, cache, rebuild, embedding cost | [Search index (index.db and examples.json)](docs/wayrune/data/search-index.md) | Stored tool vectors and model-written example requests; both can be deleted and rebuilt. |
| state.db, SQLite, calls, audit, revoked, pending, running, done, failed, denied, expiry, retention, custom store | [Calls, audit log and revocations (state.db)](docs/wayrune/data/state.md) | The SQLite file holding waiting and finished calls, the audit log, and revoked users and tokens. |
| toolscout.tools.json, manifest, tool list, status, approved, pending, blocked, hash, dependencies | [Tool list (toolscout.tools.json)](docs/wayrune/data/tool-list.md) | The committed list of tools with their status, schema, effects and code hashes; the source of truth for approval. |

The docs are maintained by Wayrune from the commits made since the last
recovery. Do not add change history to them.
<!-- wayrune:end -->
