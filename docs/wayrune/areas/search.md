---
kind: area
id: search
title: Tool search
summary: Ranks approved tools for a request with embeddings, keywords or a custom backend, and optional reranking.
keywords: [search, ranking, relevance, embeddings, vectors, BM25, keywords, rerank, examples, OpenAI, fastembed, numpy, cache, slow search, wrong tool]
sources:
  - src/toolscout/index.py
  - src/toolscout/embeddings.py
  - src/toolscout/examples.py
  - src/toolscout/rerank.py
  - tests/test_cache.py
  - tests/test_examples.py
  - tests/test_numpy.py
---

# Tool search

Turns a plain-language request into a short list of approved tools. A custom
backend is used if one is configured, otherwise embedding vectors, otherwise
in-memory BM25 keywords. It also embeds tools ahead of time and can have a model
write example requests for them.

## Where to start

- `src/toolscout/index.py#search` the whole path in one function.
- `src/toolscout/index.py#_catalog` what is held in memory and when it is reloaded.
- `src/toolscout/embeddings.py#configured` which provider is used.

## How it is reached

- `search_tools` in `src/toolscout/server.py:86` and `toolscout search` in `src/toolscout/cli.py:129`. The CLI passes no caller filter, so it lists tools the server would hide.
- `src/toolscout/index.py#prepare` after approval, and `src/toolscout/index.py#warm` in a background thread when the server starts.
- Several benchmarks call its private functions; see [benchmarks](benchmarks.md).

## What it depends on

- The [tool list](../data/tool-list.md) and its own [search index](../data/search-index.md).
- An OpenAI-compatible server, fastembed or a `module:function`, only when configured `src/toolscout/embeddings.py`.

## Rules that must hold

- Only approved tools are returned or sent to a model `src/toolscout/index.py:235`.
- The caller filter applies before a ranking is cut, so hidden tools cannot crowd out allowed ones `src/toolscout/index.py:170`.
- Reranking and custom backends can only reorder or pick from known tools `src/toolscout/rerank.py#apply`.
- A tool scores the average of its description and its best example. The description row must come first `src/toolscout/index.py#_nearest`.
- numpy and plain lists give the same order, ties broken by id `src/toolscout/index.py#_Matrix` `tests/test_numpy.py`.
- An `EmbeddingError` falls back to keywords and a `RerankError` keeps the original order. Neither fails a search `src/toolscout/index.py:178`.
- With the built-in search, when all usable tools fit in the limit, all are returned `src/toolscout/index.py:186`.
- `OPENAI_API_KEY` is sent only to the default OpenAI address; any other `base_url` needs `api_key_env` `src/toolscout/config.py#key_variable`.

## Watch out for

- A custom search backend receives the text of every approved tool, including ones the caller may not use `src/toolscout/index.py#_custom_ranking`.
- If a model server answers with a 301, 302 or 303 redirect, the API key is sent on to the new address, even on another host `src/toolscout/embeddings.py#post`.
- A custom reranker that returns dicts instead of ids fails the search, instead of keeping the first order `src/toolscout/rerank.py:62`.
- Only the `mcp` command limits numpy to one thread `src/toolscout/index.py#use_one_thread`.

## Configuration

`search.*`, `embeddings.*`, `examples.*`, `rerank.*`, `storage.directory`,
`OPENAI_API_KEY`, `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS`

## Changing it safely

Covered by `tests/test_cache.py`, `tests/test_examples.py` and
`tests/test_numpy.py`. Published accuracy figures come from
[benchmarks](benchmarks.md), and most of those scripts cost money to rerun.
