# ToolScout (0.1, early release)

Turn approved Python functions into agent tools, found by search over one MCP server.

- [Set up in your project](docs/SETUP.md)
- [Every command](docs/COMMANDS.md)
- [Users, roles and private results](docs/ACCESS.md)
- [Limits and your own checks](docs/LIMITS.md)
- [Settings: your own models, search, database, approval rules, server](docs/CONFIGURATION.md)

## Try it (PowerShell, from this folder)

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop sync
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop allow orders:get_order orders:list_orders
.\.venv\Scripts\python.exe -m toolscout.cli --root examples\shop search "look up an order"
.\.venv\Scripts\python.exe -m pytest -q
```

## Vector search (optional)

Create `toolscout.toml` in the project folder with one of:

```toml
embeddings = "openai"   # sends tool names, descriptions, parameter names and queries to OpenAI
embeddings = "local"    # needs: pip install "toolscout[local]", downloads a model on first use
```

Add `rerank = "openai"` to let `gpt-4o-mini` reorder the top 20. It is much more accurate and much slower
(about 1.6 s per search in our test, against 0.4 s), costs a model call per search, and sends the query,
tool ids and first description lines to OpenAI.

For OpenAI, put `OPENAI_API_KEY=...` in `.env` yourself. Without vectors, search uses keywords only.

With vectors on, approved tools are embedded when you run `allow` or `sync`, then kept in memory
([caching](docs/CONFIGURATION.md#caching), [measurements](benchmarks/results_v5_caching.md)).
With many tools, also install `"toolscout[fast]"` ([faster vector search](docs/CONFIGURATION.md#faster-vector-search-numpy-optional)).

## What happens when code changes (run `sync`)

| Change | Result |
|---|---|
| Comments, layout | Nothing |
| Description only | Approval kept, re-indexed |
| Code, parameters, or an imported project file | Back to review |
| Deleted or renamed | Removed |
| File cannot be parsed | Kept but disabled |

`sync --check` writes nothing and fails if the list is out of date (for CI).

## Serve it from your FastAPI app

```python
import toolscout
from fastapi import FastAPI

app = FastAPI()
toolscout.mount(app, root=".", path="/mcp")   # needs TOOLSCOUT_TOKEN (24+ characters)
```

Clients connect to `http://host:port/mcp/` (with the trailing slash) and send `Authorization: Bearer <token>`.
That one token is shared by everyone. To give each user their own, with roles, see [access](docs/ACCESS.md).
The route is [limited](docs/LIMITS.md) to 60 requests a minute per user unless you change it.
Tools still run in a separate process, so they do not share the app's in-memory objects.

## Tools that change data

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> pending
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> approve <call_id>
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> log
```

Read [SECURITY.md](SECURITY.md) before using it on anything real.

## Find candidates and see what they touch

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> scan
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> show module:function
```

`scan` and `show` read source code only. A tool with a detected change (database or file write, delete,
process, network write, shared state, `eval`) waits for approval even without `writes=True`.

The analysis errs towards false alarms: methods are matched by name across the project, and SQL that is
not a plain string counts as a write. It can still miss effects inside installed libraries. List a false
alarm under `[approval] trusted`.

## Review page

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli --root <project> review
```

Opens a page on your own machine listing each tool, what it was detected to touch and its call tree, with
Approve and Block buttons. If the code changed after the page loaded, approval is refused. The link holds a
secret that changes on every start. Pending tool *calls* are still approved with `approve <call_id>`.

## How a call flows

| File | Job |
|---|---|
| `config.py` | Reads and checks `toolscout.toml` |
| `sdk.py` | `@tool` labels a function |
| `scanner.py` | Reads source code (without running it) and builds each parameter schema |
| `registry.py` | `toolscout.tools.json`: approval and change detection |
| `index.py` | Vector search when switched on, BM25 keywords otherwise |
| `effects.py` | Call tree and detected effects |
| `rerank.py` | Optional model reordering of the top 20 |
| `review.py` | Local page to approve or block tools |
| `embeddings.py` | Local or OpenAI embeddings, off by default |
| `server.py` | MCP server with `search_tools`, `load_tool`, `call_tool`, `get_call` |
| `state.py` | Pending write calls, the audit log and revoked tokens |
| `auth.py` | Signed tokens: who is calling |
| `limits.py` | How often each caller may ask, and how many calls run at once |
| `middleware.py` | Your own checks around every request |
| `web.py` | `mount()` for FastAPI and Starlette |
| `runner.py` | Checks approval, code hash and arguments |
| `worker.py` | Runs the function in a separate process |

## Limits today

- Search quality depends on the settings: see `benchmarks/results_v3.md`. Adding example requests to docstrings helps.
- Change detection follows static imports of project files. Dynamic imports, data files and installed libraries are not tracked.
- Write detection is a heuristic, not proof.
- Class methods cannot be tools; wrap them in a top-level function.
- Only top-level functions with `str`, `int`, `float`, `bool`, `list`, `dict` (optionally `| None`) parameters.

## Test on Linux

`docker build -f Dockerfile.test .` runs the tests and installs the built package. Releasing: [docs/RELEASING.md](docs/RELEASING.md).

## Licence

MIT. See [LICENSE](LICENSE).
