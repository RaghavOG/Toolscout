# Approving calls

Tools that change data never run because a model decided they should. Each call waits for a person, who sees the
exact arguments.

## The flow

```mermaid
sequenceDiagram
    participant A as Agent
    participant T as ToolScout
    participant P as Person
    A->>T: call_tool("tools.shop:refund_order", {"order_id": "1003"})
    T-->>A: pending_approval, call_id 3f2a...
    P->>T: toolscout pending
    T-->>P: 3f2a...  tools.shop:refund_order  {"order_id": "1003"}  asked by u9
    P->>T: toolscout approve 3f2a... --by ravi
    T->>T: check again: approved, unchanged, not expired, not revoked
    T-->>P: result
    A->>T: get_call("3f2a...")
    T-->>A: done, result
```

## In your browser

`toolscout review` lists waiting calls above the tools, with the arguments and who asked. Type your name and press
**Approve and run** or **Deny**. Reload the page to see new calls. It is reachable only from the computer it runs on.

## Commands

```console
$ toolscout pending                  # calls waiting, with arguments and who asked
$ toolscout approve 3f2a...          # run it now; prints the result
$ toolscout deny 3f2a...             # refuse it
$ toolscout log                      # every event, newest first
```

Rules:

- A call can be approved **once**. Approving it again does nothing.
- It **expires** after `[run] approval_expiry` seconds (default 3600) if nobody acts.
- The tool is checked again when approved: if its code changed in the meantime, the call fails.
- After `toolscout token revoke --user asha`, Asha's waiting calls stay listed but fail if someone approves them.
- The agent sees the result with `get_call(call_id)`; only the caller who made the call can see it.

## Who may approve

Anyone who can open the review page or run `toolscout approve` on the server. To stop people approving
their own requests:

```toml
[approval]
approver_must_differ = true
```

Then every approval must say who is approving, and it cannot be the person who asked:

```powershell
toolscout approve 3f2a... --by ravi
```

The approver's name is kept in the log. The command line trusts whoever can run it, so `--by` is a record and a
guard against mistakes, not proof of identity: only people trusted to approve should have access to the project and
its database.

## Which calls wait

A call waits when the tool's `writes` is true: you wrote `writes=True`, or [sync](../concepts/tool-lifecycle.md)
detected an effect in `[approval] effects` (by default every change: database, file, delete, process, network
write, a library function that sounds like a write, module state, dynamic code), or the tool is [dangerous](dangerous-tools.md).

To let a tool you have checked run without waiting, list it as trusted. Dangerous tools wait anyway.

```toml
[approval]
trusted = ["tools.shop:add_to_wishlist"]
```

Next: [limits](limits.md).
