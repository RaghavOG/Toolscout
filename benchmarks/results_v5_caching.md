# ToolScout measurements v5: before and after the search cache (8 Dec 2026)

**Before** is commit `a243aea`. **After** adds: approved tools and vectors kept in memory, tools embedded during
`sync` / `allow` / review-page approval, vectors loaded when a server starts, and a cache of 256 request vectors.

Same laptop, connection, projects (real standard-library functions) and script (`benchmarks/real/cache.py`).
This laptop's timings swing up to about 2x between runs, so read small differences as noise.

## 1. ToolScout's own work per search (query vector already known, no network), p50 ms

Three rounds each; rounds 2 and 3 alternated old and new code.

| Search | Before (rounds 1 / 2 / 3) | After (rounds 1 / 2 / 3) |
|---|---|---|
| Vector, 100 tools | 5.8 / 14.2 / 6.1 | 2.3 / 4.3 / 2.3 |
| Vector, 500 tools | 26.1 / 61.1 / 27.7 | 21.2 / 21.3 / 9.5 |
| Vector, 1,000 tools | 52.2 / 112.1 / 53.7 | 46.5 / 39.6 / 19.7 |
| Keywords, 1,000 tools | 16.1 / 19.8 / 10.4 | 3.4 / 2.6 / 1.7 |

p95 for vector search at 1,000 tools: before 75 / 157 / 69, after 72 / 63 / 27.

## 2. Same results as before

A fingerprint of the top 20 for every request is identical for old and new code in rounds 2 and 3, for vector and
keyword search at all three sizes. (In round 1 the 1,000-tool vector fingerprints differ because the first-use test
re-embedded the tools between the two runs, and the stored vectors were therefore not the same.)

## 3. First use with an empty cache, 1,000 tools (median of 3, range)

| | Before | After |
|---|---|---|
| `sync` command | 1.2 s (0.9-1.2) | **17.0 s** (12.9-21.2): it now embeds |
| First search afterwards, new process | **16.0 s** (14.3-18.3) | 0.55 s (0.50-0.77) |

The wait moved from the first user to setup. It did not get smaller.

## 4. `search()` with OpenAI, 1,000 tools, 100 requests, p50 / p95 ms

| Requests | Before | After |
|---|---|---|
| Worded differently from anything seen | 465 / 649 | 348 / 723 |
| Worded exactly as before | 446 / 583 | **18 / 20** |

For new wording the OpenAI call dominates; do not credit the cache with that difference. How often real agents
repeat wording exactly is not known, so the second row is a best case.

## 5. HTTP server, 1,000 tools, p50 / p95 ms (one run each, 100 requests, 0 errors)

| Vector search | Before | After |
|---|---|---|
| New wording, 1 caller | 407 / 691 | 357 / 851 |
| New wording, 5 callers | 509 / 819 | 397 / 590 |
| New wording, 20 callers | 2344 / 3141 | 721 / 1028 |
| New wording, 50 callers | 8058 / 10654 | 2857 / 4618 |
| Repeated wording, 1 caller | 491 / 631 | 31 / 41 |
| Repeated wording, 20 callers | 3202 / 4131 | 440 / 783 |
| Repeated wording, 50 callers | 7752 / 12316 | 3235 / 4668 |

| Keyword search | Before | After |
|---|---|---|
| 1 caller | 44 / 71 | 12 / 14 |
| 5 callers | 176 / 261 | 40 / 49 |
| 20 callers | 860 / 1683 | 158 / 403 |
| 50 callers | 2351 / 4625 | 749 / 1165 |

First search 3 s after server start: vector 1689 to 636 ms, keywords 189 to 48 ms.

At 50 callers, repeated wording is no faster than new wording, so something other than search is the limit there.
Probably request handling plus the test client sharing the laptop; not profiled.

## 6. Cost: memory kept per server process

| Tools | Before | After |
|---|---|---|
| 100 | 0 MB | 5.2 MB |
| 500 | 0 MB | 25.9 MB |
| 1,000 | 0.1 MB | 51.7 MB |

Up to about 13 MB more once 256 request vectors are cached (estimate).

## Not changed
Model rounds per task, connection reuse, the new process per tool call, and search accuracy.

## Run it again
```powershell
git worktree add ..\toolscout-before a243aea
```
```powershell
cd benchmarks\real
```
```powershell
$env:PYTHONPATH = "..\..\..\toolscout-before\src"; python cache.py before local
```
Use the project's Python. Give `PYTHONPATH` as a full path for the `first` and `mcp` sections, which start other
processes. Remove it (`Remove-Item Env:PYTHONPATH`) and run `python cache.py after local` for the current code.
Sections: `local`, `first`, `real`, `mcp`. Raw numbers: `benchmarks/real/results/cache_*.json`.
