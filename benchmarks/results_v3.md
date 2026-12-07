# Accuracy round 2 (7 Dec 2026, 500 synthetic tools)

50 dev requests to choose settings, 50 held out.

## The real search() call (plain one-line descriptions)

| Setting | Dev: first / top 5 | Held out: first / top 5 | Time median / 95th |
|---|---|---|---|
| Vector (text-embedding-3-small) | 20% / 58% | 22% / 54% | 407 / 593 ms |
| Vector + gpt-4o-mini rerank of top 20 | 74% / 90% | 72% / 82% | 1574 / 2361 ms |

## Experiment code only (slightly different embedded text)

| Setting | Held out: first / top 5 |
|---|---|
| Small embeddings + rerank, plain | 74% / 86% |
| Small embeddings + rerank, with generated example requests | 82% / 94% |
| Large embeddings + rerank, plain | 82% / 86% |

## Read with care
- Synthetic tools and requests, written by one AI author. 50 requests: one request is 2 points.
- The held-out half has now been looked at twice; a fresh set written by someone else is needed.
- The reranker is the same model family that generated the example requests.
- 94% used generated examples, which ToolScout cannot create yet.
- Targets: 90% top 5 is not met by the product (82%); under 500 ms is not met with reranking.