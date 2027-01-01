# How search works

An agent calls `search_tools("what the user wants")` and gets back the best five approved tools it may use, each
with its parameters, so it can call one straight away.

## One search, step by step

```mermaid
flowchart LR
    Q["search_tools(query)"] --> F["Approved tools<br>this caller may use"]
    F --> K{"Vectors on?"}
    K -->|no| B["Keyword score<br>BM25 over names,<br>descriptions, examples"]
    K -->|yes| V["Embed the request<br>(cached by wording)"]
    V --> C["Score each tool:<br>average of description match<br>and best example match"]
    C --> R{"Rerank on?"}
    B --> R
    R -->|no| T["Top N with<br>parameters"]
    R -->|yes| M["A model reorders<br>the top 20"] --> T
```

1. **Filter.** Only approved tools that this caller [may use](../guides/roles.md), and
   that are [reachable](../guides/dangerous-tools.md) over this connection. A hidden tool never appears, whatever
   the search engine returns.
2. **Score.** Without an embedding model: [BM25](https://en.wikipedia.org/wiki/Okapi_BM25) keyword ranking over
   each tool's name, description and example requests (SQLite FTS5). With one: cosine similarity between the
   request's vector and each tool's vectors.
3. **Combine.** A tool has one vector for its description and one per example request. Its score is the
   **average** of the description score and its best example score, or the description score alone if it has no
   examples.
4. **Rerank** (optional). A chat model sees the request and the top 20 tools' ids and first lines, and returns them
   in a better order.
5. **Return** the top `limit` (default 5, at most `max_limit`), each with `id`, `description`, `parameters`,
   `required`, and `needs_approval` when the tool changes data. If the caller has no more tools than `limit`, all of them
   are returned, best first.

## Why example requests

People describe their problem ("my customer paid twice"); tool descriptions use the developer's words ("refund a
duplicate payment"). Example requests bridge the two.

Description and example vectors live side by side, so a request can match either. Averaging keeps a tool whose
description fits from being pushed down by another tool with one lucky example. Examples change only the order of
results; they never change what a tool does or who may use it. How to add them: [better search](../guides/search-tuning.md#example-requests).

## Measured accuracy

1,000 real Python standard-library functions (real names and docstrings), OpenAI `text-embedding-3-small` and
`gpt-4o-mini`, 200 requests of each kind written by a model. **Plain** requests reuse the documentation's words
(56% of their words appear in it); **vague** ones describe the problem in other words (11%). One run each.

Right tool in the top 5 ([raw numbers](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v8_vague.md)):

| | Plain | Vague | Time per search (p50) |
|---|---|---|---|
| Keywords only | 88.5% | 16% | ~20 ms |
| Vectors (before 0.2) | 94.5% | 51.5% | ~310 ms |
| **Vectors + example requests** | **98.5%** | **66%** | ~310 ms |
| Vectors + reranking | 98% | 61% | ~1.5 s |
| Vectors + example requests + reranking | 99.5% | 67.5% | ~1.5 s |

The example-request rows were measured through ToolScout itself (`sync` wrote the examples, then `search`). Writing
and embedding examples for 1,000 tools took about 5 minutes, once.

Tried and not used:
- **Rewriting the request** with a model before searching: worse alone (43.5% against 51.5%), and only 2 points
  better on top of examples and reranking, for another model call per search.
- **Reranking 40 candidates** instead of 20: no better.
- **Scoring a tool by its best match** (description or any example) instead of the average: better on vague
  requests (59.5%) but worse on plain ones (top 1: 77.5% → 67.5%).
- **Mixing keyword and vector rankings**: worse than vectors alone ([v2 results](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v2.md)).

Vague requests stay hard: about a third still miss the top 5. Writing your own examples for the tools that matter
most, in your users' words, is the most direct fix.

### With a real agent

`gpt-4o-mini` using the server at 1,000 tools, 100 requests of each kind ([details](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v8_vague.md)):

| | Right tool called | Answered in words instead | Time per task |
|---|---|---|---|
| Plain, before 0.2 | 61% | 26 of 100 | 5.4 s |
| Plain, 0.2 | **79%** | **11** of 100 | **3.9 s** |
| Vague, 0.2 without / with examples | 24% / 26% | 24 / 22 | 3.5 s |

Better search did not carry through to the agent for vague requests: the agent rephrases the request before
searching, then often picks a near-duplicate of the right tool. Clear, distinct descriptions matter most there.

## Agents that explain instead of calling

Some models answer "you could do this by..." instead of using a tool. ToolScout's server sends instructions telling
the agent to search and call rather than explain, and to search again with other words before giving up. MCP
clients pass these to the model. Replace them with `[server] instructions`.

`search_tools` returns parameters with each result, so the agent can call in two steps (search, call) instead of
three.

Next: [tune search for your tools](../guides/search-tuning.md).
