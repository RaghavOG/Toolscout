# Reading code without running it

ToolScout never imports your project to learn about it. Importing runs module-level code, and nothing should run
before a person has approved it. Instead it parses each file into a syntax tree with Python's
[`ast`](https://docs.python.org/3/library/ast.html) module and reads that.

From the tree it gets three things: **the parameter schema**, **the call tree** and **the detected effects**.

## Parameter schemas from type hints

```python
@tool
def list_orders(status: str | None = None, limit: int = 20) -> list:
    """List orders, newest first."""
```

becomes

```json
{
  "type": "object",
  "properties": {
    "status": {"type": ["string", "null"]},
    "limit": {"type": "integer"}
  },
  "required": [],
  "additionalProperties": false
}
```

| Python | JSON schema |
|---|---|
| `str` | `string` |
| `int` | `integer` |
| `float` | `number` |
| `bool` | `boolean` |
| `list`, `list[...]` | `array` |
| `dict`, `dict[...]` | `object` |
| `X \| None` | `[X, "null"]` |
| `Caller` | Not in the schema: filled in by the server |

A parameter without a default is required. Every call's arguments are checked against the schema before anything
runs: unknown names, missing required ones and wrong types are refused.

Not supported, and reported by `sync`: parameters without a type hint, other types (`datetime`, your classes,
`Literal`, `Union` of several types), positional-only parameters, `*args` and `**kwargs`, and more than one
`Caller`.

## The call tree

For each tool, ToolScout follows calls into **your project's own functions**, across files, and records what each
touches. `toolscout show ID` and the review page print it:

```console
$ toolscout show tools.shop:refund_order
tools/shop.py:refund_order
  ! database-write: db.execute (line 39)
  db.py:connect
Detected effects only; absence is not proof of safety.
```

Calls are resolved through imports (`from db import connect`, `import db`, relative imports, names re-exported by a
package's `__init__.py`), and in `src/` layouts. Making an object runs its class's `__init__`, so that is followed too.
Variables are replaced by what made them: after `c = httpx.Client()`, `c.post()` is a network write, also when `c` is
kept in `self`, at the top of the file, or in another project file. A function handed on instead of called, as in
`map(os.remove, paths)` or `ACTIONS = {"wipe": wipe}`, is assumed to be called. A method call such as
`repo.save()` is matched **by name** to every project class with a `save` method, which can raise false alarms on
purpose: it is better to ask about a write that is not there than to miss one that is. For names that built-in types
have too, such as `get` and `replace`, this is skipped when the object is plainly a built-in value or a library's,
going by what made it or its type hint, or when the arguments do not fit.

## Detected effects

| Effect | Detected from (examples) | Waits for a person by default |
|---|---|---|
| `database-write` | `.execute("INSERT ...")`, `.executemany`, `.executescript`, `.commit()`, `session.add`, `.save()`, `.delete()`, `insert_one`, `update_many`, `bulk_create` | Yes |
| `database-read` | `.execute("SELECT ...")`, one statement (also `EXPLAIN`, and a `PRAGMA` that only looks something up) | No |
| `file-write` | `open(..., "w")`, `write_text`, `mkdir`, `touch`, `chmod`, `os.rename`, `Path.rename`, `shutil.copy`, `shutil.move`, `gzip.open(..., "w")`, `to_csv(path)` | Yes |
| `delete` | `os.remove`, `os.unlink`, `shutil.rmtree`, `Path.unlink`, `Path.rmdir` | Yes, and [dangerous](../guides/dangerous-tools.md) |
| `process` | `subprocess.*`, `os.system`, `os.popen`, `os.exec*`, `os.spawn*`, `os.kill`, `asyncio.create_subprocess_*`, `multiprocessing.Process` | Yes, and dangerous |
| `dynamic` | `eval`, `exec`, `__import__`, `importlib.import_module`, `getattr(obj, name)(...)`, `pickle.loads`, `runpy` | Yes, and dangerous |
| `network-write` | `requests.post/put/patch/delete`, `httpx` / `aiohttp` / `urllib3` / `http.client` the same, `urlopen(data=...)`, `socket`, `smtplib`, `ftplib`, `paramiko`, `websockets` | Yes |
| `library-write` | An installed library's function whose name starts with a word like `create`, `delete`, `send`, `update`: `stripe.Refund.create`, `s3.put_object` | Yes |
| `library-call` | Any other installed library's function. Shown so you know its code was not read | No |
| `network-read` | `requests.get`, `httpx.get`, `urlopen(url)` | No |
| `state-write` | `global x`, assigning to or mutating a module-level variable (`CACHE[k] = v`, `ITEMS.append(...)`) | Yes |

An `.execute()` whose SQL is not written out, there or in a variable set to plain text, counts as a write: an f-string
could be anything. So does a second statement after a `;`, `SELECT ... INTO`, and `EXPLAIN ANALYZE` of a write, which
really runs it. A `;` counts even inside quotes or a comment, because databases disagree on where those end. SQL inside a
call counts as written out only for `text("...")` from SQLAlchemy or SQLModel and `SQL("...")` from psycopg.

Code **outside** functions, such as `os.makedirs("data")` at the top of a file, runs before every call, because each call
is a new process. The review page and `show` list what it changes. It does not make reads wait.

## What it cannot see

!!! danger "Never read an empty result as safe"
    Static analysis finds **detected** effects only. It misses:

    - What happens **inside installed libraries**. Only the name is judged, so `client.process(order)` looks harmless.
    - Anything decided **at run time**: a function that another function returns, a property that writes when read.
    - Calls through decorators or wrappers it cannot follow.
    - **Reading files.** Opening or reading a file is not reported at all.

    For those, say so yourself with `@tool(writes=True)` or `@tool(dangerous=True)`. The review page shows the
    call tree so a person can judge.

The opposite also happens: false alarms, mostly from method names shared with a writing class. List a tool you have
checked in `[approval] trusted` to let it run without waiting. A tool marked `writes=True` or dangerous always
waits.

## Change detection

The same parse produces each file's hash: the syntax tree with comments, formatting and **tool docstrings**
removed. It is the same on every Python version. So rewording a description keeps the approval, and any change to what the code does, in the tool's file or
any project file it imports, does not. See [tool lifecycle](tool-lifecycle.md#what-counts-as-a-change).
