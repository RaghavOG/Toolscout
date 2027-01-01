# Your own models and databases

Every outside service ToolScout can use is optional and replaceable. The defaults need nothing and send nothing
anywhere.

| Part | Default | Replace with |
|---|---|---|
| Embeddings | none (keyword search) | `"openai"` (any compatible server), `"local"` (fastembed), or your function |
| Reranker | none | `"openai"`, or your function |
| Example requests | none | `"openai"`, or your function |
| Search engine / vector DB | built in (SQLite + vectors) | your function |
| Call store and audit log | SQLite in `.toolscout/` | your class |
| Limit counter | in memory | your factory |
| Login | shared token | [your function](own-login.md) |

## Models from any OpenAI-compatible server

Any server that speaks the OpenAI API (for example Ollama, vLLM, LM Studio or a gateway):

```toml
[embeddings]
provider = "openai"
base_url = "http://localhost:11434/v1"
model = "nomic-embed-text"

[rerank]
provider = "openai"
base_url = "http://localhost:11434/v1"
model = "llama3.1"
json_mode = false          # if your server rejects response_format
api_key_env = "MY_API_KEY" # only if the server needs a key
```

`OPENAI_API_KEY` is sent only to OpenAI's own address. For any other address, name the variable yourself.

Run everything on your own machine with [Ollama](https://ollama.com):

```powershell
ollama pull nomic-embed-text
```

## Embeddings on this machine, no server

```powershell
python -m pip install -e "C:\path\to\toolscout[local]"
```

```toml
[embeddings]
provider = "local"
model = "BAAI/bge-small-en-v1.5"
```

The model is downloaded on first use.

## Your own functions

Or your own functions, from a module in the project:

```toml
embeddings = "my_plugins:embed"
rerank = "my_plugins:rerank"
examples = "my_plugins:write_examples"
```

```python
def embed(texts: list[str]) -> list[list[float]]: ...
def rerank(query: str, candidates: list[tuple[str, str]]) -> list[str]: ...  # (id, description) -> ids
def write_examples(tool_id: str, description: str) -> list[str]: ...       # requests a user might type
```

The agent's own model is chosen in your MCP client, not here.

Functions are named as `"module:function"`, imported from the project folder. Login, middleware and limit functions are loaded when the
server starts; the others when they are first needed.

## Your own search engine or vector database

```toml
[search]
provider = "my_plugins:search"
```

```python
def search(query: str, tools: dict[str, str], limit: int) -> list[str]:
    """tools maps id -> searchable text. Return ids, best first."""
```

You keep your index in step with `tools`. Unknown ids are dropped, so unapproved tools never appear.
`tools` is always every approved tool. When the caller may not use them all, `limit` is raised and ToolScout
removes the others from what you return.
If the function raises, the built-in search is used.

For example with a vector database you already run:

```python title="my_plugins.py"
from my_vector_db import client

def search(query: str, tools: dict[str, str], limit: int) -> list[str]:
    hits = client.query(collection="tools", text=query, top_k=limit)
    return [hit.id for hit in hits]
```

## Your own database for calls and the audit log

```toml
[storage]
directory = ".toolscout"          # where the SQLite files go
state = "my_plugins:PostgresStore"
```

The value is called with the project path and must return an object with these methods, as on
`toolscout.state.SqliteStore`: `add`, `get`, `pending`, `claim`, `finish`, `audit`, `history`, `purge(before)` for `toolscout purge`, and for
[signed tokens](signed-tokens.md) `revoke` and `revoked_at`. `add` must keep every field it is given, including `caller`,
and `audit` is passed a fifth argument, the user, when one is known.
`claim` must be atomic, for example `UPDATE ... WHERE id = ? AND status = 'pending'` and check one row
changed. Otherwise a write could run twice. Only SQLite is included; no Postgres store is shipped.

## Several server processes

```toml
[limits]
backend = "my_plugins:factory"
```

Counts are held in the server's memory: they start again on restart, and each server process counts separately.
For several servers, supply shared counting:

```python
def factory(root):
    return RedisCounts()          # your class

class RedisCounts:
    def take(self, key: str, rules: list[tuple[int, int]]) -> float:
        """rules are (most requests, within seconds). If every rule allows one more, count it and return 0.
        Otherwise count nothing and return the seconds to wait. Must be atomic."""
```

If it raises, requests are refused until it works again. `concurrent_calls` is always counted per process.
No Redis version is included.
