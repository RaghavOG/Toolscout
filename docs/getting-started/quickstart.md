# Quickstart

Five minutes, no API key. You will mark three functions, approve them, search them, call one, and approve a write.
Every output below is real.

## 1. Mark functions

Create a folder with one file (or let `toolscout init --sample` write one for you):

```python title="orders.py"
from toolscout import tool

ORDERS = {"1001": {"status": "paid", "total": 450.0}, "1002": {"status": "shipped", "total": 120.0}}


@tool
def get_order(order_id: str) -> dict:
    """Look up one order by its id."""
    return ORDERS.get(order_id, {"error": "order not found"})


@tool
def list_orders(status: str | None = None) -> list:
    """List order ids, optionally only those with one status."""
    return [i for i, order in ORDERS.items() if status in (None, order["status"])]


@tool(writes=True)  # (1)!
def refund_order(order_id: str) -> dict:
    """Refund a paid order."""
    return {"refunded": order_id}
```

1. `writes=True` says this changes data, so every call waits for a person. With a real database ToolScout detects
   writes from the code on its own; here the data is a dictionary, so we say it.

A tool is a top-level function with type hints on every parameter and a docstring. The docstring is what search
reads.

## 2. Find them

```console
$ toolscout sync
new: orders:get_order
new: orders:list_orders
new: orders:refund_order
3 tool(s) listed in toolscout.tools.json

$ toolscout list
pending   reads  orders:get_order
pending   reads  orders:list_orders
pending   writes orders:refund_order
```

`sync` read the file **without importing or running it**, built a parameter schema for each function and saved
them in `toolscout.tools.json`. All three are `pending`: no agent can see them yet.

## 3. Approve them

Open the review page, which shows each tool's call tree and what it touches, with Approve and Block buttons:

```console
$ toolscout review
```

Or approve from the command line:

```console
$ toolscout allow orders:get_order orders:list_orders orders:refund_order
approved: orders:get_order
approved: orders:list_orders
approved: orders:refund_order
```

## 4. Search

```console
$ toolscout search "look up an order"
orders:get_order  Look up one order by its id.
orders:refund_order  Refund a paid order.
orders:list_orders  List order ids, optionally only those with one status.
```

This is the ranking an agent gets from `search_tools`, except that the command does not filter by caller. Without an embedding model it uses keyword search; see
[better search](../guides/search-tuning.md) to turn on vectors.

## 5. Call it like an agent

```python title="try.py"
import asyncio

from fastmcp import Client

from toolscout import build


async def main():
    async with Client(build(".")) as agent:  # (1)!
        found = await agent.call_tool("search_tools", {"query": "look up an order"})
        print(found.data[0])
        answer = await agent.call_tool("call_tool", {"tool_id": "orders:get_order", "arguments": {"order_id": "1001"}})
        print(answer.data)
        waiting = await agent.call_tool("call_tool", {"tool_id": "orders:refund_order", "arguments": {"order_id": "1001"}})
        print(waiting.data)


asyncio.run(main())
```

1. `build(".")` is the same MCP server `toolscout mcp` runs, here inside this script. A real agent connects over
   stdio or HTTP instead: see [connect an agent](connect-an-agent.md).

```console
$ python try.py
{'id': 'orders:get_order', 'description': 'Look up one order by its id.', 'parameters': {'order_id': {'type': 'string'}}, 'required': ['order_id']}
{'status': 'done', 'result': {'status': 'paid', 'total': 450.0}}
{'status': 'pending_approval', 'call_id': 'ada3537b24786f25', 'message': 'A person must run: toolscout approve ada3537b24786f25'}
```

The read ran at once. The refund is waiting.

## 6. Approve the write

On the review page (`toolscout review`), where waiting calls are listed first, or from the command line:

```console
$ toolscout pending
ada3537b24786f25  orders:refund_order  {"order_id": "1001"}

$ toolscout approve ada3537b24786f25
{'refunded': '1001'}

$ toolscout log
2026-12-11 23:46:25  succeeded  orders:refund_order  ada3537b24786f25
2026-12-11 23:46:24  started    orders:refund_order  ada3537b24786f25
2026-12-11 23:46:24  approved   orders:refund_order  ada3537b24786f25
2026-12-11 23:46:23  requested  orders:refund_order  ada3537b24786f25
2026-12-11 23:46:23  succeeded  orders:get_order
2026-12-11 23:46:23  started    orders:get_order
```

Each call can be approved once, and expires after an hour if nobody does. The agent reads the result with
`get_call(call_id)`.

## 7. Change the code

Edit `refund_order`'s body and run `toolscout sync` again: it goes back to `pending` and stops working until you
approve it again. Editing only its docstring keeps the approval. See [tool lifecycle](../concepts/tool-lifecycle.md).

## Next

<div class="grid cards" markdown>

-   [:octicons-arrow-right-24: **Add it to a FastAPI app**](fastapi-app.md) with a database and your own login
-   [:octicons-arrow-right-24: **Connect an agent**](connect-an-agent.md) such as Claude Code

</div>
