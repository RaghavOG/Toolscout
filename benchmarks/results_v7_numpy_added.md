# ToolScout measurements v7: numpy added as an optional speed-up (8 Dec 2026)

`pip install "toolscout[fast]"`. Without numpy the code does what it did before. "Without" below means numpy was
hidden from the same code; "with" is numpy 2.5.5.

Windows laptop, 16 logical processors, Python 3.12, `text-embedding-3-small` (1,536 numbers). Scripts:
`benchmarks/real/cache.py` and `benchmarks/real/server_memory.py`. Not measured on Linux.

## Rankings
Top 20 identical with and without numpy at 100, 500 and 1,000 tools.

## Search with the query vector already known, p50 ms

| Tools | Vector, without | Vector, with | Keyword, without | Keyword, with |
|---|---|---|---|---|
| 100 | 2.3 | 0.4 | 0.6 | 0.6 |
| 500 | 9.8 | 0.7 | 2.2 | 1.1 |
| 1,000 | 19.3 | 0.8 | 1.7 | 1.6 |

Keyword search does not use numpy; differences there are run-to-run noise.

Python-visible memory kept after one search (tracemalloc), without / with: 5.2 / 7.3 MB at 100 tools,
25.9 / 10.7 MB at 500, 51.7 / 15.0 MB at 1,000.

## Running server (`toolscout mcp`), 1,000 tools, MB, median of 3

| | In RAM | Reserved |
|---|---|---|
| Without numpy | 159 | 137 |
| With numpy (one thread, set by the server) | **111** | **87** |
| With numpy, all 16 threads | 113 | 593 |

The last row is what you get without the one-thread setting.

## HTTP server, 1,000 tools, vector search, p50 ms (range of 3 rounds), no errors

| Callers at once | New wording, without | New wording, with | Repeated, without | Repeated, with |
|---|---|---|---|---|
| 1 | 397-408 | 342-347 | 62-74 | 23-27 |
| 5 | 522-535 | 357-364 | - | - |
| 20 | 1428-1506 | 456-490 | 895-975 | 445-495 |
| 50 | 3236-3760 | 1703-2305 | 3125-3368 | 1120-1837 |

New wording includes the call to OpenAI, so part of any difference is the network.

The first search 3 s after the server started showed no clear change: 956-1232 ms without, 655-2213 ms with.

Keyword server: no change. Its first round without numpy was about twice as fast as every other round of either
kind (for example 765 ms against 1568-2075 ms at 50 callers), which shows how much this laptop varies.

## One change from the v6 test
The usual numpy multiply (`block @ query`) can give two identical vectors scores that differ in the last digit,
so their order changed from the plain-list order (19 of 20 trials at 7 and 1,001 tools). ToolScout uses
`einsum` instead, which kept ties in id order. It takes 0.16 ms at 1,000 tools and 1.8 ms at 5,000
(multiply: 0.11 and 0.56 ms).
