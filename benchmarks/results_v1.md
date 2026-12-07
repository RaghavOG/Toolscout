Requests: 100. Tools are synthetic.

## Quality

| Tools | Method | Right tool first | In top 5 | MRR |
|---|---|---|---|---|
| 100 | keyword | 1% | 7% | 0.04 |
| 100 | vector | 49% | 85% | 0.66 |
| 100 | combined | 21% | 67% | 0.41 |
| 500 | keyword | 0% | 5% | 0.03 |
| 500 | vector | 21% | 56% | 0.36 |
| 500 | combined | 12% | 40% | 0.26 |

## Local search time (median, no model or network time)

| Tools | Keyword | Combined |
|---|---|---|
| 100 | 2 ms | 7 ms |
| 500 | 4 ms | 26 ms |
| 5000 | 24 ms | 234 ms |

## Prompt size (estimated at 4 characters per token)

| Tools | All loaded | With ToolScout | Smaller by |
|---|---|---|---|
| 100 | 5,504 | 453 | 91.8% |
| 500 | 28,229 | 453 | 98.4% |
| 5000 | 291,418 | 453 | 99.8% |

## Notes (baseline, 7 Dec 2026, text-embedding-3-small, before any tuning)
- Target of 90% in top 5 at 500 tools is missed: best is vector at 56%.
- Combined search is worse than vector alone.
- Requests were written to avoid the tools' own words, which is hard on keyword search. Not a sample of real user requests.
- Tools and descriptions are synthetic and short; requests and tools were written by the same author (an AI assistant).
- Some wrong answers may be arguably right among look-alike tools; not reviewed.
- Task success with a model was not measured.
- Prompt sizes are estimates and assume one search and one loaded tool.
- Search time excludes the embedding call (about 380-490 ms with OpenAI in an earlier 3-tool test).
