# v9: accuracy rerun on 0.3.1

Measured 31 December 2026, one Windows laptop, one run each. Same generated projects (standard-library functions
with stub bodies) and same test requests as v4 and v8, on copies that were synced and approved again, because 0.3
hashes code differently. Example requests and embeddings written for the earlier runs were reused where unchanged.
`text-embedding-3-small`, `gpt-4o-mini`. Raw results: `real/results/v9_*.json`.

## Agent

| Setup | Requests | Right tool | No call | Tokens per task | Time p50 |
|---|---|---|---|---|---|
| All 100 tools loaded | 45 plain | 75.6% | 10 | 7,841 | 1.6 s |
| ToolScout, 100 tools | 45 plain | 91.1% | 3 | 1,215 | 3.9 s |
| ToolScout, 100 tools, rerank | 45 plain | 91.1% | 3 | 1,079 | 5.7 s |
| ToolScout, 1,000 tools, no examples or server instructions | 100 plain | 72% | 12 | 1,205 | 3.7 s |
| the same with rerank | 100 plain | 75% | 11 | 1,166 | 5.0 s |
| ToolScout, 1,000 tools, examples | 100 plain | 81% | 11 | 1,124 | 3.9 s |
| ToolScout, 1,000 tools, examples | 100 vague | 28% | 23 | 1,797 | 4.2 s |
| ToolScout, 1,000 tools, no examples | 100 vague | 25% | 28 | 2,257 | 4.6 s |

Differences of a few points are noise: with 45 requests one answer is 2.2 points. Against 0.2 (88.9%, 79%, 26%)
nothing has measurably changed.

## Context

ToolScout's four tools: 189 prompt tokens at any size (156 in v4; the tool descriptions have grown). All 100 tools:
7,742. 128 tools: 10,235. 129 or more: refused by the API.

## Search, top 5, 1,000 tools, 200 requests of each kind

| Search | Plain | Vague |
|---|---|---|
| Keywords | 88.5% | 16.5% |
| Vectors | 94.5% | 51.5% |
| Vectors + examples | 98.5% | 66% |
| Vectors + rerank | 98% | 61% |
| Vectors + examples + rerank | 99.5% | 67.5% |
