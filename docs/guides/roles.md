# Roles and record ownership

```python
from toolscout import Caller, tool

@tool(roles=["member"])
def my_loans(caller: Caller) -> list:
    """The books I still have."""
    return loans_for(caller.user_id)

@tool(roles=["member", "librarian"])
def member_loans(member_id: int, caller: Caller) -> list:
    """The books one member still has."""
    if not caller.has_role("librarian") and str(member_id) != caller.user_id:
        raise PermissionError("not your record")
    return loans_for(member_id)
```

- `roles` lists who may use the tool; having **one** of them is enough. A tool you cannot use is not shown in search
  and looks the same as one that does not exist.
- ToolScout fills in a parameter annotated `Caller`. The agent never sees it and cannot set it. A tool with one is
  only available to identified callers.
- Import them exactly as `from toolscout import Caller, tool`, and write the settings out as plain values. If
  ToolScout cannot read them, the tool is left out and `sync` says why.
- Changing `roles` sends the tool back to review.

**ToolScout cannot know who owns a record.** A tool that takes `member_id`, `account_id` and the like must check it
against the caller itself. The review page and `toolscout check` warn when such a tool does not ask for the caller.

## How a caller reaches a tool

| Tool has | Nobody identified (stdio, `none`, `shared`) | Identified caller |
|---|---|---|
| Nothing | Offered | Offered |
| `roles=[...]` | Hidden | Offered if they have one of the roles |
| A `Caller` parameter | Hidden | Offered (and to those roles, if any) |

## Checking ownership

```python
@tool(roles=["member", "support"])
def get_order(order_id: str, caller: Caller) -> dict:
    """Look up one order by its id."""
    order = orders.get(order_id)
    if order is None or (order.user_id != caller.user_id and not caller.has_role("support")):
        return {"error": "order not found"}  # (1)!
    return order.as_dict()
```

1. Answer "not found" rather than "not yours", so a caller cannot learn which ids exist.

## Calls and their results

`get_call` answers only the user who made the call; to anyone else the call does not exist. `pending` and `log` on
the command line show every call and who asked.

Next: [dangerous tools](dangerous-tools.md).
