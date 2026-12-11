# Add it to a FastAPI app

A small shop: a SQLite database, members and support staff, and an API-key login of its own. ToolScout is mounted at
`/mcp` and uses **the app's own users table** to decide who is calling. The full project is in
[`examples/starter`](https://github.com/RaghavOG/Toolscout/tree/main/examples/starter); the code on this page is
included from those files.

```
starter/
├── app.py            your FastAPI app, with ToolScout mounted
├── login.py          your login: who is calling, and their limits
├── db.py             your database code
├── setup_db.py       creates the demo database
├── tools/shop.py     the functions agents may use
├── toolscout.toml    ToolScout settings
└── try_it.py         calls the server like an agent
```

## The tools

```python title="tools/shop.py"
--8<-- "examples/starter/tools/shop.py"
```

What each shows:

| Tool | Point |
|---|---|
| `find_products` | Open to every caller; `examples` help search match "is the blender in stock" |
| `my_orders` | Only members; `caller` is filled in by the server, so the agent cannot ask for someone else's orders |
| `get_order` | Takes an id, so **the tool checks ownership** itself. ToolScout cannot know who owns a record |
| `refund_order` | Its `UPDATE` is detected as a database write: every call waits for a person |
| `delete_order` | `dangerous=True`: never offered over HTTP |

## The login

```python title="login.py"
--8<-- "examples/starter/login.py"
```

Your function receives the request (headers, cookies, client address, path; never the body) and returns a
`Caller`, a user id, or `None`. Swap the body for whatever your app already uses: a session cookie, a JWT from your
identity provider, a gateway header. See [your own login](../guides/own-login.md).

## The app

```python title="app.py"
--8<-- "examples/starter/app.py"
```

## The settings

```toml title="toolscout.toml"
--8<-- "examples/starter/toolscout.toml"
```

Naming the login in the settings, rather than passing `authenticate=` to `mount()`, means `toolscout check` and
`toolscout mcp --transport http` use the same login.

## Run it

```powershell
python setup_db.py
toolscout sync
toolscout review          # or: toolscout allow tools.shop:find_products tools.shop:my_orders ...
toolscout check
python -m uvicorn app:app --port 8000
```

Without an OpenAI key, delete the `embeddings` and `examples` lines first; search then uses keywords.

In a second terminal:

```console
$ python try_it.py
Asha searches: ['tools.shop:my_orders', 'tools.shop:find_products', 'tools.shop:get_order']
Asha's orders: {'status': 'done', 'result': [{'id': '1001', ...}, {'id': '1002', ...}]}
Asha asks for Ravi's order: {'status': 'done', 'result': {'error': 'order not found'}}
Asha tries a refund: Tool not available: tools.shop:refund_order
Meera asks for a refund: {'status': 'pending_approval', 'call_id': 'd2b71cd76c8d17d2', ...}
Meera tries to delete over HTTP: Tool not available: tools.shop:delete_order
```

```console
$ toolscout approve d2b71cd76c8d17d2 --by u9
The person who asked for a call cannot approve it.

$ toolscout approve d2b71cd76c8d17d2 --by asha
{'order': '1003', 'refunded': True, 'by': 'u9'}
```

A request with no key gets HTTP 401. The app's own `/health` route is untouched.

??? info "The client script"

    ```python title="try_it.py"
    --8<-- "examples/starter/try_it.py"
    ```

## Doing the same in your project

- [x] Install ToolScout into your project's environment
- [x] Put `@tool` on the functions agents should use, with type hints and a docstring
- [x] Write `login.py` around your existing login
- [x] Add `toolscout.toml`; name the login in `[auth] mode`
- [x] `sync`, `review`, `check`
- [x] `toolscout.mount(app)` in your app
- [x] Commit `toolscout.toml` and `toolscout.tools.json`; ignore `.toolscout/` and `.env`

Before other people use it, read [going to production](../guides/production.md).
