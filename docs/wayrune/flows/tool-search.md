---
kind: flow
id: tool-search
title: Searching for a tool
summary: How an agent's search_tools request is checked, ranked and answered, with every fallback.
keywords: [search_tools, find tool, ranking, embeddings, fallback, keywords, rerank, warm up, slow search, no results]
sources:
  - src/toolscout/server.py
  - src/toolscout/web.py
  - src/toolscout/limits.py
  - src/toolscout/middleware.py
  - src/toolscout/index.py
  - src/toolscout/embeddings.py
  - src/toolscout/rerank.py
  - src/toolscout/registry.py
---

# Searching for a tool

Trigger: an agent calls `search_tools`, over stdio or HTTP.

## Steps

1. At server start a background thread prepares search `src/toolscout/index.py#warm`.
2. Over HTTP, the guard checks origin, login and size, and attaches the caller's identity `src/toolscout/web.py#_Guard`.
3. Over HTTP, the request counts towards the minute and day limits. The concurrent-call limit does not apply `src/toolscout/server.py:63`.
4. Middleware runs around the search `src/toolscout/middleware.py#run`.
5. The approved tools are taken from memory, and reloaded only if the list file changed `src/toolscout/index.py#_catalog`.
6. Tools this caller may not use are removed before ranking `src/toolscout/registry.py#may_use` `src/toolscout/registry.py#reachable`.
7. A custom backend ranks them if set `src/toolscout/index.py#_custom_ranking`. Otherwise the query is embedded and compared with stored vectors `src/toolscout/index.py#_nearest`. Otherwise keywords are used `src/toolscout/index.py#_keyword_ranking`.
8. If switched on, a model reorders the top candidates `src/toolscout/rerank.py#apply`.
9. The agent gets ids, first description lines and parameters, with `needs_approval` on tools that write `src/toolscout/index.py:186`.

## When it fails

- **Embedding the tools fails:** keywords are used, and embedding is tried again after 10 seconds `src/toolscout/index.py:73`.
- **Embedding the query fails:** keywords are used, but there is no pause. Each new query can wait up to `embeddings.timeout` while the service is down `src/toolscout/index.py:283`.
- **Other errors:** only `EmbeddingError` leads to the keyword fallback. A locked `index.db` or a plugin that cannot be imported fails the search `src/toolscout/index.py:178`.
- **Reranking fails:** the first order is kept `src/toolscout/index.py:184`.
- **Early searches can wait:** the vector lock is held while tools are embedded `src/toolscout/index.py:64`.
- **Changed code:** search checks approval but not code hashes, so it can list a tool that `load_tool` then refuses `src/toolscout/index.py:235`.

Searches are not written to the audit log.

## Not followed

The path inside FastMCP, from the HTTP body to `search_tools`.
