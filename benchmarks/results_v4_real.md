# ToolScout measurements v4: real functions, real services (8 Dec 2026)

## Setup
- **Tools:** 100, 500 and 1,000 real functions and methods from the Python 3.12 standard library, with their real
  names, parameter names and docstrings. Bodies are stubs and every parameter is typed `str`.
- **Requests:** written by `gpt-4o-mini`, one per target tool. "Plain" requests are written from the docstring
  (56% of their words also appear in it). "Hard" requests describe the problem and avoid its words (11%).
- **Services:** OpenAI `text-embedding-3-small` and `gpt-4o-mini`; Qdrant Cloud (Seoul, ap-northeast-2);
  Pinecone serverless (us-east-1). Client: one Windows laptop, one home connection, one run.
- Scripts and raw numbers: `benchmarks/real/`.

## 1. Accuracy: right tool in the results (200 requests; 45 at 100 tools)

| Plain requests | 100 tools top1 / top5 | 500 top1 / top5 | 1,000 top1 / top5 |
|---|---|---|---|
| Keywords only | 86.7 / 95.6 | 74.0 / 91.5 | 63.0 / 88.5 |
| Vector (local, Qdrant or Pinecone: identical) | 93.3 / 100 | 82.0 / 98.5 | 77.5 / 94.5 |
| Vector + rerank | 100 / 100 | 88.5 / 99.0 | 84.0 / 98.0 |

| Hard requests | 500 top1 / top5 | 1,000 top1 / top5 |
|---|---|---|
| Keywords only | 9.0 / 19.0 | 5.5 / 16.0 |
| Vector | 26.5 / 61.5 | 20.0 / 51.5 |
| Vector + rerank | 44.0 / 74.0 | 31.5 / 61.5 |

Real users will probably fall between the two sets. The 90% top-5 target is met for plain requests and
**missed badly** for vague ones.

## 2. Search latency, the real `search()` call (ms, 100 requests each)

| Setup | 500 p50 / p95 | 1,000 p50 / p95 / p99 |
|---|---|---|
| Keywords only | 6 / 6 | 18 / 33 / 45 |
| OpenAI vector, local SQLite | 386 / 530 | 454 / 596 / 764 |
| Qdrant plug-in | 835 / 1000 | 844 / 949 / 1002 |
| Pinecone plug-in | 1565 / 1758 | 1611 / 1820 / 1929 |
| Vector + rerank | 1518 / 1892 | 1604 / 2068 / 2446 |

## 3. Where the time goes (p50, ms)

| Part | New connection | Kept-alive |
|---|---|---|
| Embed the query (OpenAI) | 311 | 266 |
| Qdrant query | 509-522 | 138-139 |
| Pinecone query | 1251-1277 | 253-264 |
| Rerank top 20 | 1053-1167 | not measured |

| Local work | 100 | 500 | 1,000 tools |
|---|---|---|---|
| Keyword ranking | 0.3 | 0.9 | 1.6 |
| Vector ranking | 8.5 | 51 | 100 |
| Read the tool list file | 1.2 | 5.4 | 12 |
| First vector search (embeds every tool) | 1,216 | 5,745 | **12,235** |

## 4. Network (10 samples, p50 ms)

| Host | DNS | TCP connect | TLS handshake | Route |
|---|---|---|---|---|
| OpenAI | 0.5 | 9 | 89 | 8 hops, reached |
| Qdrant | 1.3 | 139 | 295 | trace stopped answering after hop 5 |
| Pinecone | 1.1 | 256 | 661 | trace stopped answering after hop 5 |

The full hop count to Qdrant and Pinecone could not be measured: later routers do not reply to traces.

Network requests per search: keywords 0; local vector 1; vector database 2; rerank adds 1. Without
connection reuse each also pays a TCP and TLS handshake.

## 5. MCP server at 1,000 tools (p50 / p95 ms)

| Step | stdio | HTTP on this laptop |
|---|---|---|
| `search_tools`, keywords | 27 / 48 | 50 / 87 |
| `search_tools`, vector | 465 / 717 | 466 / 619 |
| `load_tool` | 16 / 36 | 31 / 52 |
| `call_tool` (starts a new Python process) | 226 / 309 | 262 / 316 |

Server start: about 1.2 s.

## 6. Many callers at once (HTTP, one server process, 100 requests; 0 errors)

| Callers | Keyword search p50 / p95 | Vector search p50 / p95 | `call_tool` p50 / p95 (60 requests) |
|---|---|---|---|
| 1 | 42 / 75 | 483 / 702 | 250 / 326 |
| 5 | 155 / 249 | 914 / 1197 | 294 / 522 |
| 20 | 787 / 1576 | 2764 / 3770 | 832 / 2431 |
| 50 | 2331 / 4755 | 6941 / 9056 | not run |

Roughly (callers divided by p50), one process handles about **20-25 keyword searches or 7 vector searches per
second**. The likely cause for vector search is the 100 ms pure-Python ranking; not profiled.

## 7. Prompt tokens (reported by the API)

| Setup | Prompt tokens |
|---|---|
| ToolScout's four tools, any size | 156 |
| All 100 tools loaded | 7,742 |
| All 128 tools loaded | 10,235 |
| 129 or more | **refused by the API** |
| 500 / 1,000 tools | about 38,700 / 77,300 (estimate) |

## 8. A real model doing the requests (`gpt-4o-mini`, plain requests)

| Setup | Right tool | Made a call | Right when it called | Tokens per task | Time p50 / p95 |
|---|---|---|---|---|---|
| All tools loaded, 100 | 75.6% | 36 of 45 | 94.4% | 7,839 | 1.5 / 3.8 s |
| ToolScout vector, 100 | 88.9% | 40 of 45 | 100% | 1,219 | 5.1 / 10.5 s |
| ToolScout + rerank, 100 | 84.4% | 38 of 45 | 100% | 1,256 | 6.4 / 10.0 s |
| ToolScout vector, 1,000 | 61.0% | 74 of 100 | 82.4% | 1,257 | 5.4 / 9.8 s |
| ToolScout + rerank, 1,000 | 60.0% | 72 of 100 | 83.3% | 1,288 | 6.4 / 10.9 s |

Many misses are the model explaining instead of calling ("How can I...?" requests). Replaying 26 of the
no-call cases at 1,000 tools: the right tool was in its search results in 22, it answered in words in 17, and 9
made a call the second time, so results vary between runs. Reranking did not help the agent.

## 9. Indexing

| | 100 | 500 | 1,000 tools |
|---|---|---|---|
| `sync` | 0.4 s | 0.5 s | 1.1 s |
| Embedding all tools | 1.1 s | 5.0 s | 9.7 s |
| Upload to Qdrant | 7.3 s | 7.2 s | 3.2 s |
| Upload to Pinecone | 12.1 s | 3.9 s | 5.8 s |

## What the numbers say
1. **At 1,000 tools the built-in SQLite search beats both cloud vector databases** on speed, with identical ranking.
2. ToolScout cuts tokens per task by about 84% at 100 tools, and works past the API's 128-tool limit.
3. The cost is time: about 3 model rounds, so 5 s against 1.5 s per task.
4. Fix first: embed during `sync` (first search takes 12 s), reuse connections, faster vector ranking,
   keep a warm worker for calls.

## Limits
Standard library functions are not business tools, and many are near-duplicates, which makes matching harder.
Requests are machine-written. One machine, one region, one run; cloud latency depends on where you are.
