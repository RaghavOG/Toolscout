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

Calls are resolved through imports (`from db import connect`, `import db`, relative imports). A method call such as
`repo.save()` is matched **by name** to every project class with a `save` method, which can raise false alarms on
purpose: it is better to ask about a write that is not there than to miss one that is.

## Detected effects

| Effect | Detected from (examples) | Waits for a person by default |
|---|---|---|
| `database-write` | `.execute("INSERT ...")`, `.executemany`, `.executescript`, `.commit()`, `session.add`, `.save()`, `.delete()`, `insert_one`, `update_many`, `bulk_create` | Yes |
| `database-read` | `.execute("SELECT ...")` (also `PRAGMA`, `EXPLAIN`) | No |
| `file-write` | `open(..., "w")`, `write_text`, `mkdir`, `touch`, `chmod`, `os.rename`, `shutil.copy`, `shutil.move` | Yes |
| `delete` | `os.remove`, `os.unlink`, `shutil.rmtree`, `Path.unlink`, `Path.rmdir` | Yes, and [dangerous](../guides/dangerous-tools.md) |
| `process` | `subprocess.*`, `os.system`, `os.popen`, `os.exec*`, `os.spawn*` | Yes, and dangerous |
| `dynamic` | `eval`, `exec`, `__import__`, `importlib.import_module`, `getattr(obj, name)(...)` | Yes, and dangerous |
| `network-write` | `requests.post/put/patch/delete`, `httpx` / `aiohttp` the same, `urlopen(data=...)`, `socket`, `smtplib` | Yes |
| `network-read` | `requests.get`, `httpx.get`, `urlopen(url)` | No |
| `state-write` | `global x`, assigning to or mutating a module-level variable (`CACHE[k] = v`, `ITEMS.append(...)`) | Yes |

An `.execute()` whose SQL is not a plain text literal starting with `SELECT`, `PRAGMA` or `EXPLAIN` counts as a
write: an f-string or a variable could be anything.

## What it cannot see

!!! danger "Never read an empty result as safe"
    Static analysis finds **detected** effects only. It misses:

    - What happens **inside installed libraries** (`stripe.Refund.create(...)` is not recognised as a write).
    - Anything decided **at run time**: a function chosen from a dictionary, a method on an object passed in.
    - Calls through decorators or wrappers it cannot follow.

    For those, say so yourself with `@tool(writes=True)` or `@tool(dangerous=True)`. The review page shows the
    call tree so a person can judge.

The opposite also happens: false alarms, mostly from method names shared with a writing class. List a tool you have
checked in `[approval] trusted` to let it run without waiting. A tool marked `writes=True` or dangerous always
waits.

## Change detection

The same parse produces each file's hash: the syntax tree with comments, formatting and **tool docstrings**
removed. So rewording a description keeps the approval, and any change to what the code does, in the tool's file or
any project file it imports, does not. See [tool lifecycle](tool-lifecycle.md#what-counts-as-a-change).
