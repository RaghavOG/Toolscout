# MCP tools

What every agent sees, whatever the number of tools behind them. There is no approve tool over MCP: approving is
for people.

## `search_tools`

```python
search_tools(query: str, limit: int = 0) -> list[dict]
```

Finds approved tools this caller may use. A `limit` of 0 means `[search] limit` (5); it is capped at `[search] max_limit` (20).

```json
[
  {
    "id": "tools.shop:refund_order",
    "description": "Refund a paid order. The money goes back to the card it was paid with.",
    "parameters": {"order_id": {"type": "string"}},
    "required": ["order_id"],
    "needs_approval": true
  }
]
```

`needs_approval` appears only on tools that change data.

## `load_tool`

```python
load_tool(tool_id: str) -> dict
```

The full description and JSON schema of one tool. Optional: search results already carry the parameters.

```json
{
  "id": "tools.shop:get_order",
  "description": "Look up one order by its id.",
  "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}},
                 "required": ["order_id"], "additionalProperties": false},
  "writes": false
}
```

## `call_tool`

```python
call_tool(tool_id: str, arguments: dict) -> dict
```

=== "A read"

    ```json
    {"status": "done", "result": {"status": "paid", "total": 450.0}}
    ```

=== "A write"

    ```json
    {"status": "pending_approval", "call_id": "d2b71cd76c8d17d2",
     "message": "A person must run: toolscout approve d2b71cd76c8d17d2"}
    ```

The result is whatever the function returned, which must be under `[run] max_result_chars`. Besides JSON types, dates,
`Decimal`, `UUID`, paths, enums, sets, dataclasses and Pydantic models are converted; anything else is refused.

## `get_call`

```python
get_call(call_id: str) -> dict
```

```json
{"status": "done", "result": {"order": "1003", "refunded": true, "by": "u9"}}
```

| `status` | Meaning |
|---|---|
| `pending` | Waiting for a person |
| `running` | Approved and being run now |
| `done` | Approved and run; `result` holds the answer |
| `failed` | Approved but failed; `result` holds the reason |
| `denied` | A person refused it |
| `expired` | Nobody acted within `[run] approval_expiry` |

Only the caller who made the call can read it; to anyone else it is an unknown call.

## Errors

Refusals come back as MCP tool errors with a message for the model:

| Message | Why |
|---|---|
| `Tool not available: ID` | Not approved, blocked, not this caller's role, dangerous over HTTP, or does not exist. These look the same on purpose |
| `Tool code changed since approval, run sync: ID` | The code no longer matches what was approved |
| `Bad arguments. Unknown: [...]. Missing: [...].` | Unknown or missing arguments |
| `Bad type for 'NAME', expected string.` | A mistyped argument |
| `Too many requests. Try again in N seconds.` | Rate limit |
| `Too many of your calls are running. Wait for one to finish.` | Concurrency limit |
| `Tool took longer than N seconds.` | Time limit |
| `Tool failed: TypeError: ...` | The function raised; the type and message are passed on |
| `Tool result is too large.` | Over `max_result_chars` |
| `Unknown call: ID` | Wrong id, or another caller's call |
| Your text | Raised as `Refused` by your middleware |

## Server instructions

Sent to the client when it connects, and passed by most clients to the model:

> These tools act on this application's data. When a request could be answered or done by a tool, use one instead
> of explaining how the user could do it: call search_tools with a short description of the task, then call_tool
> with the best match. If nothing fits, search again with other words before saying no tool exists. Calls that
> change data wait for a person to approve them; tell the user the call_id.

Replace with `[server] instructions`.
