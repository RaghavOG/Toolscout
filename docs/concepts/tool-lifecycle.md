# Tool lifecycle

A function becomes a tool in four steps, and goes back to review whenever what it does changes.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> pending: sync finds @tool
    pending --> approved: allow / Approve
    pending --> blocked: block / Block
    approved --> pending: code changed (sync)
    approved --> blocked: block
    blocked --> approved: allow
    blocked --> blocked: code changed (stays blocked)
    approved --> approved: only the docstring changed
    approved --> [*]: function removed
```

| Status | Agents see it | Can be called |
|---|---|---|
| `pending` | No | No |
| `approved` | Yes, if the caller [may use it](../guides/roles.md) | Yes, while the code matches |
| `blocked` | No | No |

## 1. Mark

```python
from toolscout import tool

@tool
def get_order(order_id: str) -> dict:
    """Look up one order by its id."""
```

Anything not marked is never offered. `toolscout scan` lists public functions that are not marked yet, with what
they touch, to help you choose. See [writing tools](../guides/writing-tools.md).

## 2. Sync

`toolscout sync` reads every `.py` file under the project root (skipping `.venv`, `venv`, `.git`, `__pycache__`,
`node_modules`, `.toolscout`, `tests`, `build`, `dist` and anything in `[scan] exclude`) and records, for each
tool:

| Field | From |
|---|---|
| `description` | The docstring |
| `parameters` | A JSON schema built from the type hints |
| `effects` | What the call tree touches ([detected](static-analysis.md)) |
| `writes` | `writes=True`, or a detected effect in `[approval] effects` |
| `hash` | The file's code, ignoring comments, layout and tool docstrings |
| `dependencies` | Hashes of every project file it imports, directly or indirectly |
| `roles`, `dangerous`, `examples`, `caller` | From `@tool(...)` and a `Caller` parameter |

Sync reports each tool as one of:

```console
new: tools.shop:get_order          first time seen, now pending
changed: tools.shop:refund_order   code changed, back to pending
described: tools.shop:my_orders    only the docstring changed, approval kept
removed: tools.shop:old_report     the function is gone
disabled: tools.shop:broken        its file cannot be parsed, switched off until fixed
```

`toolscout sync --check` changes nothing and exits 1 if the list is out of date: use it in CI.

## 3. Approve

On the review page (`toolscout review`) or with `toolscout allow ID...`. The review page shows each tool's
parameters, call tree with line numbers, detected effects, roles, examples and warnings.

The decision is saved in `toolscout.tools.json`, so it goes through code review with everything else.

## 4. Serve

Approved tools are indexed for search: on sync, on allow, and when the server starts. Agents find them with
`search_tools`.

## What counts as a change

Every call checks again, at the moment it runs, that the hash of the tool's file and of every file it imports still
matches what was approved. The worker then checks the bytes it is about to run once more, so the file cannot change
in between.

| You change | Result |
|---|---|
| The function's body | Back to review |
| A helper in another project file it imports | Back to review |
| A parameter, type hint or default | Back to review |
| `roles=`, `dangerous=`, `writes=` or `examples=` | Back to review |
| The tool's docstring | Approval kept; search uses the new text |
| Comments, blank lines, formatting | Nothing |
| An installed library (`pip install -U`) | Nothing: ToolScout only hashes your project's files |

Until you run `sync` and approve again, a changed tool answers *"Tool code changed since approval, run sync"*.

!!! warning "Deploys"
    Run `sync` and approve **before** deploying, and commit `toolscout.tools.json`. A server whose files do not
    match the approved list refuses those tools rather than running unreviewed code.
