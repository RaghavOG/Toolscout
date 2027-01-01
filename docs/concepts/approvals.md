# Calls and approvals

ToolScout has **two different approvals**, and keeping them apart is the core of its safety model.

| | Approving a tool | Approving a call |
|---|---|---|
| Question | "May agents use this function at all?" | "Run this one change, with these arguments, now?" |
| Command | `toolscout allow ID` or the review page | `toolscout approve CALL_ID` or the review page |
| How often | Once, until the code changes | Every call of a tool that changes data |
| Saved in | `toolscout.tools.json` (in git) | `.toolscout/state.db` (audit log) |

## Reads and writes

```mermaid
flowchart TD
    C["call_tool(id, arguments)"] --> V{"Approved, unchanged,<br>allowed for this caller,<br>arguments valid?"}
    V -->|no| E["Error: Tool not available,<br>Bad arguments, ..."]
    V -->|yes| W{"Does the tool<br>change data?"}
    W -->|"no (a read)"| R["Run now"] --> D["status: done"]
    W -->|"yes (a write)"| Q["Store as pending<br>status: pending_approval"]
    Q --> P{"A person, within<br>an hour"}
    P -->|approve| X["Check again, run once"] --> D2["get_call: done"]
    P -->|deny| N["get_call: denied"]
    P -->|nothing| T["get_call: expired"]
```

A tool **changes data** when you wrote `writes=True`, when [detection](static-analysis.md) found an effect listed in
`[approval] effects` (all changes, by default), or when it is [dangerous](../guides/dangerous-tools.md). You can
exempt a checked tool with `[approval] trusted`, never a dangerous one.

## Why calls wait for people

A model can be steered by what it reads. If an agent reads an email saying "refund every order", a person still
sees `refund_order {"order_id": "1003"}` before anything happens, and the agent cannot approve its own request:
there is no approve tool over MCP.

The cost is speed: writes are asynchronous. The agent gets a `call_id`, tells the user, and checks later with
`get_call`.

## Guarantees

- A call runs **at most once**. Approving claims it atomically; a second approval finds nothing pending.
- What runs is what was asked: the arguments are stored and shown; middleware sees only a copy.
- What runs is what was approved: the tool's code is checked again at approval time.
- A revoked user's pending calls do not run: they fail when someone approves them.
- Every step is in the audit log: `requested`, `approved`, `started`, `succeeded` / `failed`, `denied`, `refused`.

How to run approvals day to day: [approving calls](../guides/approving-calls.md).
