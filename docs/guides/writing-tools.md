# Writing tools

A tool is an ordinary Python function. Agents only ever see its name, its first docstring line and its parameters,
so those are its interface.

## The shape

```python title="tools/billing.py"
from toolscout import Caller, tool


@tool(roles=["support"], examples=["customer says they paid twice"])
def refund_duplicate(payment_id: str, reason: str | None = None, *, caller: Caller) -> dict:
    """Refund a payment that was charged twice.

    Only the second of two identical payments can be refunded. Returns the refund id.
    """
    ...
```

| Rule | Why |
|---|---|
| Top-level function in a `.py` file under the project root | Methods, nested and lambda functions are not found |
| A type hint on every parameter | The schema is built from them; see [allowed types](../concepts/static-analysis.md#parameter-schemas-from-type-hints) |
| A docstring | It is what search reads and what the agent sees |
| Returns data | Text, numbers, `bool`, `None`, lists and dicts. Dates, `Decimal`, `UUID`, enums, sets, dataclasses and Pydantic models inside them are converted. Other objects are refused |
| One function per name in a file | A second `def` with the same name would run instead of the one you approved |

The tool's id is `module.path:function`, from its file: `tools/billing.py` gives `tools.billing:refund_duplicate`.

## Find candidates

```console
$ toolscout scan
```

Lists public top-level functions that are not marked yet, what each was detected to touch, and whether it needs type
hints or a docstring.

## Docstrings

The first line is what agents and the reranker see; the rest is shown by `load_tool` and searched.

=== "Found"

    ```python
    def refund_duplicate(payment_id: str) -> dict:
        """Refund a payment that was charged twice."""
    ```

=== "Not found"

    ```python
    def proc_dup(pid: str) -> dict:
        """Handles dup txn reversal via PSP."""
    ```

More in [better search](search-tuning.md#write-descriptions-that-are-found).

## Parameters

- Name them the way people talk: `order_id`, `email`, `start_date`.
- Dates and enums: use `str` and say the format in the docstring ("date as YYYY-MM-DD"; "status: paid, shipped or
  cancelled"). Check the value in the function.
- Give optional parameters a default. `X | None = None` is allowed.
- Keep it small: ten parameters confuse models.

## Who is calling

Add one parameter annotated `Caller` to receive the identified caller. It can be anywhere in the signature, is not
part of the schema, and makes the tool available only to identified callers. See
[roles and record ownership](roles.md).

## Async

`async def` tools work: the worker runs them with `asyncio.run`.

```python
@tool
async def weather(city: str) -> dict:
    """Current weather for a city."""
    async with httpx.AsyncClient() as client:
        return (await client.get(f"https://api.example.com/weather/{city}")).json()
```

## Errors

Raise an exception to fail. The agent sees `Tool failed: ValueError: no such order`, the exception type and message,
so keep messages short and free of secrets. Or return an error value (`{"error": "order not found"}`) when the agent
should treat it as an answer.

## Printing and logging

Each call runs in its own process; anything it prints or logs is discarded and cannot be mistaken for the result. When a
tool raises, the traceback goes to the server's log under `toolscout.runner`. To keep more, log to a file or service.

## Database connections and settings

Each call starts a new process, so connect inside the function (or a helper it calls), not at import time of a
shared app object. Give tools their settings with `[run] env_file`:

```toml
[run]
env_file = "tools.env"      # DATABASE_URL=..., one per line
```

## Changes it makes

ToolScout [detects](../concepts/static-analysis.md) most writes. Inside a library it
goes by the function's name (`stripe.Refund.create`). When the name gives nothing away, say so:

```python
@tool(writes=True)
def close_books(month: str) -> dict:
    """Close the accounts for one month."""
    return ledger.process(month)
```

Mark irreversible actions `dangerous=True` to keep them [off HTTP](dangerous-tools.md).

## Testing tools

Tools are plain functions: test them as you test any code. To test them through ToolScout:

```python
from fastmcp import Client
from toolscout import build

async def test_refund_waits_for_a_person():
    async with Client(build(".")) as client:
        answer = await client.call_tool("call_tool", {"tool_id": "tools.billing:refund_duplicate",
                                                      "arguments": {"payment_id": "p1"}})
        assert answer.data["status"] == "pending_approval"
```

This needs the tool approved in `toolscout.tools.json`. Run `toolscout sync --check` in CI so an unreviewed change
fails the build.
