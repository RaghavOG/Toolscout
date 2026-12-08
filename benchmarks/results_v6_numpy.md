# ToolScout measurements v6: how to keep vectors in memory (8 Dec 2026)

Three forms: **lists** (current code, commit `733461e`), **packed** arrays (standard library) and **numpy** 2.5.5.
This is a test only. ToolScout itself is unchanged and does not use numpy.

Windows laptop, 16 logical processors, Python 3.12, 1,536-number vectors from `text-embedding-3-small`.
Each form and size ran in its own process; speed figures are medians of 3 rounds. The 5,000 case repeats the
1,000 vectors five times, so it measures cost only. Script: `benchmarks/real/vector_forms.py`.

## Same results
For all 200 requests at 100, 500 and 1,000 tools, packed and numpy returned the same top 1, top 5 and top 20 as
lists.

## One comparison of the request with every tool (ms)

| Tools | Lists | Packed | numpy | numpy, 1 thread |
|---|---|---|---|---|
| 100 | 1.7 | 2.7 | 0.05 | 0.05 |
| 500 | 8.5 | 12.9 | 0.15 | 0.13 |
| 1,000 | 17.0 | 28.1 | 0.22 | 0.26 |
| 5,000 | 184 | 285 | 0.70 | 1.12 |

Whole `search()` at 1,000 tools with the query vector already known: lists 40 ms, packed 62 ms, numpy 0.9 ms,
numpy with 1 thread 0.7 ms.

Comparisons per second at 1,000 tools with 8 threads: lists 22, packed 15, numpy about 7,300.

## Memory added, MB (one run)

| Tools | Lists, in RAM | Packed, in RAM | numpy, in RAM | numpy, 1 thread, in RAM |
|---|---|---|---|---|
| 100 | 5.6 | 0.4 | 10.3 | 9.1 |
| 1,000 | 60.5 | 6.8 | 14.7 | 13.7 |
| 5,000 | 309 | 34 | 40 | 39.5 |

**Reserved** memory is different for numpy. With its default threads it reserved about 550 MB (576 MB at 5,000
tools), almost all of it on import and never filled. With `OPENBLAS_NUM_THREADS=1`: 41 MB at 100 tools, 46 MB at
1,000, 71 MB at 5,000. For lists and packed, reserved and in-RAM are about equal.

## Other costs of numpy
12.6 MB download, 54 MB on disk, 55-170 ms to import when a process starts.

## What it means
- numpy is far faster at every size and uses much less RAM than lists from a few hundred tools up.
- At 100 tools it uses about 4 MB more RAM than lists, and the time saved is under 2 ms.
- Packed arrays save the most memory but are the slowest.
- A new request still waits about 300 ms for OpenAI, so at 1,000 tools numpy would save roughly a tenth of it.

## If adopted (not built)
- Optional: `pip install "toolscout[fast]"`; keep lists when numpy is missing.
- Set one numpy thread only in ToolScout's own server process. Inside someone else's app, leave their settings.
- Not measured: Linux, and a server under load with numpy.
