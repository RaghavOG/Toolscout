# Why ToolScout

## The problem: tools cost context

A model that can call functions is sent a **definition** of every function with every request: its name, a
description and a JSON schema of its parameters. That text is paid for, and it competes with the conversation for
the model's attention.

| Tools loaded | Prompt tokens before the user says anything (`gpt-4o-mini`) |
|---|---|
| ToolScout's 4 tools, any number behind them | **189** |
| 100 tools | 7,742 |
| 128 tools | 10,235 |
| 129 tools | **refused by the API** |
| 1,000 tools | about 77,300 (estimated; cannot be sent) |

Three things go wrong as the list grows:

1. **Cost and latency** rise with every request, whether or not a tool is used.
2. **Accuracy falls.** With 100 similar definitions in view, the model picks the wrong one more often.
3. **A hard limit.** The OpenAI API refuses more than 128 tools in one request.

Real applications easily have hundreds of useful functions: every report, lookup and admin action.

## The idea: search first, then load

Instead of every definition, the agent gets four small tools:

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent (model)
    participant T as ToolScout
    U->>A: "Is order 1001 paid?"
    A->>T: search_tools("look up an order")
    T-->>A: get_order(order_id), list_orders(status), ...
    A->>T: call_tool("orders:get_order", {"order_id": "1001"})
    T-->>A: {"status": "paid", "total": 450.0}
    A-->>U: "Yes, it is paid: 450."
```

The catalogue can grow to thousands of functions without the prompt growing at all. The cost is one or two extra
model turns per task.

## Measured

`gpt-4o-mini` given each request, either with all tools loaded or through ToolScout
([full results](../benchmarks.md)):

| 100 real functions, 45 plainly worded requests | All tools loaded | ToolScout |
|---|---|---|
| Right tool called | 75.6% | **91.1%** |
| Tokens per task | 7,841 | **1,215** (−85%) |
| Time per task (p50) | **1.6 s** | 3.9 s |

At 1,000 tools there is nothing to compare with: loading them all is refused. ToolScout 0.3.1 calls the right tool
for **81%** of plainly worded requests at that size, in 3.9 s.

!!! note "The honest trade-off"
    ToolScout is slower per task than loading a handful of tools, because the agent searches before calling. Below
    about 20–30 tools, loading them all is simpler and faster. ToolScout pays off when the catalogue is large, grows,
    or must be controlled.

## The second problem: control

Giving an agent your functions also raises questions a plain tool list does not answer:

- **Which** functions may it use? Someone should approve each one, and approval should end when the code changes.
- **What do they touch?** A function that deletes data should not run because a model guessed it should.
- **Who is asking?** Agents act for users; a member should not reach another member's records.
- **How much?** A looping agent should not run up a bill or hold the server.

ToolScout answers these with [static analysis](static-analysis.md), [approval](approvals.md),
[your own login](../guides/authentication.md) and [limits](../guides/limits.md).

## When not to use it

- You have a few tools that rarely change: give them to the model directly.
- Your tools are not Python functions in a codebase you control.
- You need tools from other MCP servers in the same search: ToolScout only searches its own.
