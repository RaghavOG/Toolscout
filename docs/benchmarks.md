---
hide:
  - navigation
---

# Benchmarks

Every number on this site was measured, on one Windows laptop and one home connection, usually in one run. Scripts
and raw results are in [`benchmarks/`](https://github.com/RaghavOG/Toolscout/tree/main/benchmarks). Read small
differences as noise: this laptop's timings swing up to 2× between runs.

## Setup

- **Tools:** 100, 500 and 1,000 real functions from the Python 3.12 standard library, with their real names,
  parameter names and docstrings. Bodies are stubs.
- **Requests:** written by `gpt-4o-mini`, one per target tool. **Plain** requests reuse the documentation's words
  (56% of their words appear in it). **Vague** requests describe the problem in other words (11%).
- **Models:** OpenAI `text-embedding-3-small` and `gpt-4o-mini`.

## Context cost

Prompt tokens before the user says anything, as reported by the API:

| Setup | Prompt tokens |
|---|---|
| ToolScout's four tools, any size | **156** |
| All 100 tools loaded | 7,742 |
| All 128 tools loaded | 10,235 |
| 129 or more | refused by the API |
| 1,000 tools | about 77,300 (estimate) |

## A real agent

`gpt-4o-mini` given each request with the tools, answering on its own.

| Setup | Requests | Right tool called | Tokens per task | Time p50 |
|---|---|---|---|---|
| All tools loaded, 100 tools | 45 plain | 75.6% | 7,839 | 1.5 s |
| ToolScout, 100 tools | 45 plain | **88.9%** | **1,219** | 5.1 s |
| ToolScout 0.1, 1,000 tools | 100 plain | 61% | 1,257 | 5.4 s |
| **ToolScout 0.2, 1,000 tools** | 100 plain | **79%** | 1,092 | 3.9 s |
| ToolScout 0.2, 1,000 tools | 100 vague | 26% | about 1,900 | 3.5 s |

From 0.1 to 0.2 the number of tasks the model answered in words instead of calling fell from 26 to 11 of 100.
Three changes made that together (server instructions, parameters in search results, example requests); they were
not measured separately. On vague requests the agent rewords the request before searching, then often picks a
near-duplicate tool, so better search did not carry through.

Sources: [v4](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v4_real.md), [v8](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v8_vague.md).

## Search accuracy

Right tool in the top 5, 1,000 tools, 200 requests of each kind:

| Search | Plain | Vague | p50 per search |
|---|---|---|---|
| Keywords only | 88.5% | 16% | ~20 ms |
| Vectors | 94.5% | 51.5% | ~310 ms |
| **Vectors + example requests** | **98.5%** | **66%** | ~310 ms |
| Vectors + reranking | 98% | 60% | ~1.5 s |
| Vectors + examples + reranking | 99% | 68% | ~1.5 s |

Writing example requests for 1,000 tools took 304 s, once. None of the 200 test requests had a near-copy among the
examples. Sources: [v4](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v4_real.md), [v8](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v8_vague.md).

## Search speed

1,000 tools, 100 requests, p50 / p95 ms:

| Search | Time |
|---|---|
| Keywords | 18 / 33 |
| Vectors, built-in SQLite | 454 / 596 |
| Vectors, Qdrant Cloud plug-in | 844 / 949 |
| Vectors, Pinecone plug-in | 1,611 / 1,820 |
| Vectors, wording seen before (cache) | **18 / 20** |

With vectors, most of the time is the embedding request. The built-in store ranked identically to both cloud vector
databases and was faster at this size. Sources: [v4](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v4_real.md),
[v5](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v5_caching.md).

## Comparing vectors (numpy)

| Tools | Without / with numpy | Memory without / with |
|---|---|---|
| 100 | 2 ms / under 0.1 ms | 6 MB / 10 MB |
| 1,000 | 17 ms / under 1 ms | 61 MB / 15 MB |
| 5,000 | 184 ms / about 2 ms | 309 MB / 40 MB |

Sources: [v6](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v6_numpy.md), [v7](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v7_numpy_added.md).

## Limits of these numbers

- One model family (OpenAI), one machine, one connection, mostly one run.
- Standard-library functions are not your application's functions; your descriptions decide your results.
- Requests were written by a model, not collected from real users. Real users probably fall between plain and
  vague.
- Running a call starts a new Python process, about 250 ms, not included in search times.

## Run them yourself

The scripts in [`benchmarks/real/`](https://github.com/RaghavOG/Toolscout/tree/main/benchmarks/real) start a full
run as soon as they are started (there is no dry-run option). They need an OpenAI key in `.env`, take minutes, and
call paid APIs.
