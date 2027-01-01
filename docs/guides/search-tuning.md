# Better search

## The settings, from cheapest to most accurate

| Setting | Sends to a model | Cost per search | Good for |
|---|---|---|---|
| Nothing (keywords, BM25) | Nothing | Nothing, ~20 ms | Requests that use the tool's own words |
| `embeddings = "openai"` or `"local"` | Tool texts once; each new request wording | One embedding (or none, locally) | Most uses |
| + `examples = "openai"`, or `@tool(examples=[...])` | Each approved tool once, when approved | Nothing extra | **Requests worded the way people talk** |
| + `rerank = "openai"` | The request and the top 20 tool names and first lines | One chat call, about +1 s | When accuracy matters more than speed |

```toml
# toolscout.toml (short form)
embeddings = "openai"
examples = "openai"
rerank = "openai"      # optional
```

Put `OPENAI_API_KEY=...` in `.env` yourself. Any OpenAI-compatible server, a local model, or your own functions can
be used instead: see [your own models](custom-backends.md).

## Check what agents will find

```console
$ toolscout search "customer was charged twice"
tools.billing:refund_duplicate  Refund a duplicate payment.
tools.billing:get_payment  Look up one payment.
...
```

This runs the same ranking `search_tools` does, but without filtering by caller: it can list any approved tool.

## Example requests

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

## Write descriptions that are found

- First line: what it does, in plain words. That line is what agents and reranking see.
- Mention the things people will name: "invoice", "refund", "order".
- Two tools that do nearly the same thing confuse everyone; merge them or say how they differ.
- Keep the first line short; put details, units and edge cases after it.
- Name parameters the way people talk: `order_id`, not `oid`.

## Speed

| | Typical time per search at 1,000 tools |
|---|---|
| Keywords | ~20 ms |
| Vectors (request wording seen before) | ~20 ms |
| Vectors (new wording) | ~350–450 ms, mostly the embedding request |
| + reranking | about +1 s |

Example requests add no time per search. With many tools install `toolscout[fast]` (numpy). See [benchmarks](../benchmarks.md).

## Caching

Search keeps approved tools and their vectors in memory. It reads them again only when `toolscout.tools.json`
changes, so approving or blocking a tool takes effect on the next search without a restart.

With embeddings on, `sync`, `allow` and approval on the review page embed new or reworded **approved** tools
straight away, so nobody's first search has to wait. If that fails, the command still succeeds and a later search
tries again. `sync --check` sends nothing.

The vectors of the last 256 requests are remembered, so a request worded exactly the same is not sent to the model
again:

```toml
[search]
query_cache = 256   # 0 switches it off
```

If you change the code of your own `embed` function but not its name, delete `.toolscout/index.db` and restart.

## Faster vector search (numpy)

Install the `fast` extra. With vectors on, ToolScout then holds and compares them with [numpy](https://numpy.org).
There is nothing to set: it is used whenever it can be imported, and without it plain Python lists give the same
ranking.

Measured on a Windows laptop with 1,536-number vectors
([comparison](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v6_numpy.md), [in the finished server](https://github.com/RaghavOG/Toolscout/blob/main/benchmarks/results_v7_numpy_added.md)):

| Tools | Compare without / with | Extra memory without / with |
|---|---|---|
| 100 | 2 ms / under 0.1 ms | 6 MB / 10 MB |
| 1,000 | 17 ms / under 1 ms | 61 MB / 15 MB |
| 5,000 | 184 ms / about 2 ms | 309 MB / 40 MB |

It is worth installing from a few hundred tools. It does not shorten the wait for the embedding model.

By default numpy also sets memory aside for every processor, about 500 MB on a 16-processor machine, most of it never
used. `toolscout mcp` loads numpy with one thread to avoid this; tools it runs are not affected. If you use `mount()`
or `register()` inside your own app, ToolScout leaves your numpy settings alone. To choose yourself, set
`OPENBLAS_NUM_THREADS` before starting.
