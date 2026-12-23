---
kind: data
id: search-index
title: Search index (index.db and examples.json)
summary: Stored tool vectors and model-written example requests; both can be deleted and rebuilt.
keywords: [index.db, vectors, embeddings, examples.json, tool_vectors, cache, rebuild, embedding cost]
sources:
  - src/toolscout/index.py
  - src/toolscout/examples.py
---

# Search index (index.db and examples.json)

Kept in the storage directory. `index.db` has one table, `tool_vectors`, defined
in `src/toolscout/index.py#_store_vectors`. `examples.json` holds example
requests written by a model `src/toolscout/examples.py#generate`. The keyword
index is not stored; it is built in memory `src/toolscout/index.py#_Catalog`.

Both files can be rebuilt from the tool list, but that repeats the paid model
calls when a paid provider is used.

## Who writes it

- `src/toolscout/index.py#prepare`, after a sync or approval and when a server starts.
- `src/toolscout/index.py#search`, when it finds approved tools that are not embedded yet.

## Who reads it

- `src/toolscout/index.py#search`, through the in-memory catalog.
- The review page shows the example requests `src/toolscout/review.py:95`.
- Benchmarks. `benchmarks/real/vector_forms.py` reads a table named `vectors`, which the product no longer writes.

## Rules that must hold

- Row 0 of a tool is its description and later rows are its examples `src/toolscout/index.py#_load_vectors`.
- Vectors have length 1, so a dot product is the similarity `src/toolscout/index.py#_normalised`.
- They are keyed by model and by a hash of the tool's text, so only changed tools are embedded again `src/toolscout/index.py:326`.
- Old rows are removed only after the new vectors have arrived `src/toolscout/index.py:329`.
- Only approved tools are stored `src/toolscout/index.py:235`.
