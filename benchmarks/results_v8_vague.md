# ToolScout measurements v8: vaguely worded requests (9–10 Dec 2026)

## Setup
- 1,000 real Python standard-library functions (real names and docstrings, stub bodies), as in
  [v4](results_v4_real.md).
- 200 **plain** requests (56% of their words appear in the tool's documentation) and 200 **vague** ones (11%),
  written by `gpt-4o-mini`. Same sets as v4.
- OpenAI `text-embedding-3-small` and `gpt-4o-mini`. One Windows laptop, one run.
- Example requests: 5 per tool, written by `gpt-4o-mini` from each tool's id, description and parameter names.
  The model never saw the test requests. **None** of the 200 vague requests had a near-copy among its tool's
  examples (word overlap above 60%).
- Scripts: `real/vague.py` (comparing ideas), `real/product_vague.py` (through ToolScout itself). Raw numbers:
  `real/results/vague.json`, `product_vague_search.json`, `product_vague_agent.json`.

## 1. Ideas compared (top 5 / top 1, %)

| | Vague | Plain |
|---|---|---|
| Description only (before) | 51.5 / 20.0 | 94.5 / 77.5 |
| + examples, tool scores its **best** match | 59.5 / 33.0 | 94.5 / 67.5 |
| + examples, tool scores the **average** of description and best example | **63.0** / 33.5 | **97.0** / 80.5 |
| Request rewritten by a model first | 43.5 / 20.0 | 93.0 / 62.5 |
| Description + rerank 20 | 60.0 / 32.0 | 98.0 / 84.0 |
| Best-match examples + rerank 20 | 69.5 / 38.0 | 97.5 / 85.0 |
| Best-match examples + rewrite + rerank 20 | 71.5 / 37.0 | 98.0 / 83.0 |

The average was chosen because it improved both sets; each half of both sets moved the same way. Rewriting cost a
model call per search and helped little, so it was not built. Reranking 40 candidates was not better than 20.

## 2. Through ToolScout (`sync` wrote the examples, then `search`)

| | Vague top 5 / top 1 | Plain top 5 / top 1 | Search time p50 / p95 |
|---|---|---|---|
| Before (v4) | 51.5 / 20.0 | 94.5 / 77.5 | ~450 ms |
| **Examples** | **66.0** / 36.5 | **98.5** / 78.0 | 310 / 490 ms |
| Examples + rerank | 68.0 / 37.5 | 99.0 / 83.0 | 1,510 / 2,150 ms |

Writing and embedding examples for 1,000 tools: 304 s, once.

## 3. A real agent (`gpt-4o-mini` through the MCP server, stdio, first 100 requests of each set)

New in 0.2 besides examples: search returns parameters, and the server's instructions (given to the model, as MCP
clients do) say to use a tool rather than explain.

| | Right tool called | No call made | Wrong tool | Tokens per task | Model rounds | Time p50 |
|---|---|---|---|---|---|---|
| Plain, before (v4) | 61% | 26 | 13 | 1,257 | | 5.4 s |
| **Plain, 0.2 with examples** | **79%** | **11** | 10 | **1,092** | 2.2 | **3.9 s** |
| Vague, 0.2 without examples | 24% | 24 | 52 | 2,025 | 3.0 | 3.5 s |
| Vague, 0.2 with examples | 26% | 22 | 52 | 1,840 | 2.8 | 3.6 s |

## What the numbers say
1. For plainly worded requests the agent got much better: right tool 61% → 79%, half as many "explained instead
   of calling" cases, fewer tokens, faster. This mixes three changes (instructions, parameters in results,
   examples); they were not measured apart.
2. Examples raise **search** accuracy on vague requests a lot (51.5% → 66% top 5) but the **agent** barely
   (24% → 26%, within noise for 100 requests). The agent does not search with the user's words: it rephrases them,
   and then often calls a near-duplicate of the right tool (52 of 100 wrong picks).
3. So the next gains for vague requests are on the agent side: showing more of each tool's description in
   results, or letting the model choose among more candidates, not only better ranking.

## Limits
Standard-library functions are not business tools and many are near-duplicates, which makes the wrong-pick rate
higher than in a typical app. Requests are machine-written. One run; 100 agent tasks per row. During the agent run
one search fell back to keywords after an OpenAI timeout.
