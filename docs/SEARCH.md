# Search: how agents find the right tool

An agent calls `search_tools("what the user wants")` and gets back the best five approved tools it may use, each
with its parameters, so it can call one straight away.

## The settings, from cheapest to most accurate

| Setting | Sends to a model | Cost per search | Good for |
|---|---|---|---|
| Nothing (keywords, BM25) | Nothing | Nothing, ~2 ms | Requests that use the tool's own words |
| `embeddings = "openai"` or `"local"` | Tool texts once; each new request wording | One embedding (or none, locally) | Most uses |
| + `examples = "openai"`, or `@tool(examples=[...])` | Each approved tool once, when approved | Nothing extra | **Requests worded the way people talk** |
| + `rerank = "openai"` | The request and the top 20 tool names and first lines | One chat call, about +1 s | When accuracy matters more than speed |

```toml
# toolscout.toml
embeddings = "openai"
examples = "openai"
rerank = "openai"      # optional
```

Put `OPENAI_API_KEY=...` in `.env` yourself. Any OpenAI-compatible server, or your own functions, can be used
instead: see [configuration](CONFIGURATION.md#your-own-models).

## Example requests

People describe their problem ("my customer paid twice"); tool descriptions use the developer's words ("refund a
duplicate payment"). Example requests bridge the two.

**Written by you**, in the code:

```python
@tool(examples=["customer was charged twice", "undo a double payment"])
def refund_duplicate(payment_id: str) -> dict:
    """Refund a duplicate payment."""
```

Used even with vector search off. Up to 20 per tool. Changing them sends the tool back to review, like any
setting in `@tool`.

**Written by a model**, when a tool is approved:

```toml
[examples]
provider = "openai"      # or "module:function", or "none" (default)
model = "gpt-4o-mini"
count = 5
```

- `sync`, `allow` and approving on the review page write them; so does the server at start, in the background, for
  any approved tool without them. Searches made meanwhile use the descriptions alone.
- Kept in `.toolscout/examples.json`, written again only when a tool's description or parameters change, and shown
  on the review page.
- A tool whose examples could not be written is searched without them and tried again next time.
- About 1,000 short model calls for 1,000 tools, made 8 at a time (`workers`): about 5 minutes, once.

**How they are used.** A tool's score is the **average** of how well the request matches its description and how
well it matches its best example. Taking the best of the two instead found more vague requests but fewer plain ones;
the average improved both (table below).

Examples change only the order of results. They never change what a tool does or who may use it.

## Measured accuracy

1,000 real Python standard-library functions (real names and docstrings), OpenAI `text-embedding-3-small` and
`gpt-4o-mini`, 200 requests of each kind written by a model. **Plain** requests reuse the documentation's words
(56% of their words appear in it); **vague** ones describe the problem in other words (11%). One run each.

Right tool in the top 5 ([raw numbers](../benchmarks/results_v8_vague.md)):

| | Plain | Vague | Time per search (p50) |
|---|---|---|---|
| Keywords only | 88.5% | 16% | ~20 ms |
| Vectors (before 0.2) | 94.5% | 51.5% | ~310 ms |
| **Vectors + example requests** | **98.5%** | **66%** | ~310 ms |
| Vectors + reranking | 98% | 60% | ~1.5 s |
| Vectors + example requests + reranking | 99% | 68% | ~1.5 s |

The example-request rows were measured through ToolScout itself (`sync` wrote the examples, then `search`). Writing
and embedding examples for 1,000 tools took about 5 minutes, once.

Tried and not used:
- **Rewriting the request** with a model before searching: worse alone (43.5% against 51.5%), and only 2 points
  better on top of examples and reranking, for another model call per search.
- **Reranking 40 candidates** instead of 20: no better.
- **Scoring a tool by its best match** (description or any example) instead of the average: better on vague
  requests (59.5%) but worse on plain ones (top 1: 77.5% → 67.5%).
- **Mixing keyword and vector rankings**: worse than vectors alone ([v2 results](../benchmarks/results_v2.md)).

Vague requests stay hard: about a third still miss the top 5. Writing your own examples for the tools that matter
most, in your users' words, is the most direct fix.

### With a real agent

`gpt-4o-mini` using the server at 1,000 tools, 100 requests of each kind ([details](../benchmarks/results_v8_vague.md)):

| | Right tool called | Answered in words instead | Time per task |
|---|---|---|---|
| Plain, before 0.2 | 61% | 26 of 100 | 5.4 s |
| Plain, 0.2 | **79%** | **11** of 100 | **3.9 s** |
| Vague, 0.2 without / with examples | 24% / 26% | 24 / 22 | 3.5 s |

Better search did not carry through to the agent for vague requests: the agent rephrases the request before
searching, then often picks a near-duplicate of the right tool. Clear, distinct descriptions matter most there.

## Agents that explain instead of calling

Some models answer "you could do this by..." instead of using a tool. ToolScout's server sends instructions telling
the agent to search and call rather than explain, and to search again with other words before giving up. MCP
clients pass these to the model. Replace them with `[server] instructions`.

`search_tools` returns parameters with each result, so the agent can call in two steps (search, call) instead of
three.

## Speed

| | Typical time per search at 1,000 tools |
|---|---|
| Keywords | ~20 ms |
| Vectors (request wording seen before) | ~20 ms |
| Vectors (new wording) | ~350–450 ms, mostly the embedding request |
| + reranking | about +1 s |

Example requests add no time per search. With many tools install `toolscout[fast]` (numpy). See
[caching](CONFIGURATION.md#caching).

## Write descriptions that are found

- First line: what it does, in plain words. That line is what agents and reranking see.
- Mention the things people will name: "invoice", "refund", "order".
- Two tools that do nearly the same thing confuse everyone; merge them or say how they differ.
