---
kind: area
id: benchmarks
title: Benchmarks
summary: Hand-run scripts behind the published accuracy, speed, memory and token figures; most of them cost money to run.
keywords: [benchmark, accuracy, tokens, latency, memory, measure, results, Qdrant, Pinecone, OpenAI cost, published numbers]
sources:
  - benchmarks/*.py
  - benchmarks/*.md
  - benchmarks/real/*.py
---

# Benchmarks

Scripts that produced the numbers in the README and docs. The top level uses
made-up tools; `benchmarks/real/` uses standard-library functions with live
services. No test or CI job runs any of them.

## Before you run one

Most scripts start paid work as soon as they are launched, and several have no
`--help`.

- **Free:** `benchmarks/run.py` (without `--openai`), `benchmarks/real/vector_forms.py` (slow, Windows only), and `benchmarks/real/measure.py` with `network`.
- **Deletes local files:** `benchmarks/real/build.py` rebuilds the generated projects.
- **Changes cloud accounts:** `benchmarks/real/load.py` creates and fills Qdrant collections and a Pinecone index.
- **Costs the most:** `benchmarks/real/vague.py` makes about 2,400 rerank calls even with its caches full.
- **Trap:** `benchmarks/real/server_memory.py` treats any argument, `--help` included, as a folder and starts its runs `benchmarks/real/server_memory.py:64`.

## Which script made which report

| Report | Scripts |
|---|---|
| `benchmarks/results_v1.md` | an older version of `benchmarks/run.py` |
| `benchmarks/results_v2.md` | `benchmarks/experiments.py` |
| `benchmarks/results_v3.md` | `benchmarks/product.py`, `benchmarks/experiments2.py` |
| `benchmarks/results_v4_real.md` | `measure.py`, `hard.py`, `agent.py`, `why.py`, `load.py` in `benchmarks/real/` |
| `benchmarks/results_v5_caching.md` | `benchmarks/real/cache.py` |
| `benchmarks/results_v6_numpy.md` | `benchmarks/real/vector_forms.py` |
| `benchmarks/results_v7_numpy_added.md` | `benchmarks/real/cache.py`, `benchmarks/real/server_memory.py` |
| `benchmarks/results_v8_vague.md` | `benchmarks/real/vague.py`, `benchmarks/real/product_vague.py` |

## What it depends on

- Private functions of [search](search.md), such as `_vector_ranking` and `_keyword_ranking`. Renaming one breaks scripts that no test covers.
- OpenAI, Qdrant and Pinecone through `benchmarks/real/services.py`.

## Rules that must hold

- The real scripts run in order: `build.py`, then `toolscout sync` in each project by hand, then `load.py`, then the rest `benchmarks/real/load.py:55`.
- They do not run in parallel, because they rewrite the same `toolscout.toml` `benchmarks/real/cache.py#configure`.
- A rerun overwrites the raw results behind a published report `benchmarks/real/measure.py#save`.
- In `benchmarks/results_v8_vague.md`, the "average of description and best example" row (63.0 and 97.0) has no script or saved data behind it. The product's own figures are in `benchmarks/real/results/product_vague_search.json`.
- The reports are records of older versions. Some statements in them no longer describe the code, such as v6 saying numpy is not used.

## Configuration

`OPENAI_API_KEY` (read from the repository's `.env` file only),
`QDRANT_CLUSTER_URL`, `QDRANT_API_KEY`, `PINECONE_API_KEY`, `TOOLSCOUT_TOKEN`,
`OPENBLAS_NUM_THREADS`, `PYTHONPATH`

## Changing it safely

The figures are repeated by hand in `README.md`, `docs/index.md`,
`docs/benchmarks.md`, `docs/concepts/why.md`, `docs/concepts/search.md` and
`docs/use-cases.md`.
