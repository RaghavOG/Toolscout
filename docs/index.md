---
title: ToolScout
hide:
  - navigation
  - toc
---

<div class="ts-hero" markdown>

<span class="ts-badge">v0.3.1 · Python 3.12+ · MIT</span>

# Give agents every tool.<br>Show them only the right one.

ToolScout turns approved Python functions into agent tools, found by search over one MCP server.
Your code is read, never run, until a person approves it.

[Get started](getting-started/index.md){ .md-button .md-button--primary }
[How it works](concepts/architecture.md){ .md-button }
[PyPI](https://pypi.org/project/toolscout/){ .md-button }

`pip install toolscout`

</div>

<div class="ts-stats">
<div class="ts-stat"><strong>4</strong><span>tools the agent sees, whatever the number behind them</span></div>
<div class="ts-stat"><strong>−85%</strong><span>tokens per task against loading 100 tools</span></div>
<div class="ts-stat"><strong>98.5%</strong><span>right tool in the top 5, plain requests, 1,000 tools</span></div>
<div class="ts-stat"><strong>81%</strong><span>right tool called by a real agent, plain requests, 1,000 tools</span></div>
</div>

```python
from toolscout import Caller, tool

@tool
def get_order(order_id: str) -> dict:
    """Look up one order by its id."""
    ...

@tool(roles=["support"], examples=["customer was charged twice"])
def refund_order(order_id: str, caller: Caller) -> dict:  # (1)!
    """Refund a paid order."""
    ...
```

1. When the body writes to the database, ToolScout detects it from the code and every call waits for a person.
   `caller` is filled in by the server from your app's login; the agent can never set it.

```powershell
toolscout sync       # read the code, find @tool functions, detect what they touch
toolscout review     # approve or block each one in your browser
toolscout mcp        # serve the four tools to any MCP client
```

## Everything a production tool server needs

<div class="grid cards" markdown>

-   :material-magnify:{ .lg } **Search, not a tool dump**

    ---

    Agents call `search_tools("what the user wants")` and get the five best tools with their parameters.
    Vector search, example requests and optional reranking.

    [:octicons-arrow-right-24: How search works](concepts/search.md)

-   :material-file-code-outline:{ .lg } **Reads code without running it**

    ---

    Parameter schemas from type hints. Database writes, deletes, processes and `eval` detected from the call tree.

    [:octicons-arrow-right-24: Static analysis](concepts/static-analysis.md)

-   :material-account-check-outline:{ .lg } **Your login, your rules**

    ---

    Plug in your app's own login, API keys, a gateway, or built-in signed tokens. Roles, and a server-filled
    `Caller` for record ownership.

    [:octicons-arrow-right-24: Who may connect](guides/authentication.md)

-   :material-hand-back-right-outline:{ .lg } **Humans approve changes**

    ---

    Writes wait for a person, run once, and expire. Dangerous tools stay off the network. Nobody approves their
    own request.

    [:octicons-arrow-right-24: Calls and approvals](concepts/approvals.md)

-   :material-speedometer:{ .lg } **Limits and middleware**

    ---

    Per-user rate, size and concurrency limits, different limits per caller, and your own checks around every
    request.

    [:octicons-arrow-right-24: Limits](guides/limits.md)

-   :material-puzzle-outline:{ .lg } **Bring your own everything**

    ---

    Embeddings, reranker, vector database, search engine, call store and limit counter are all replaceable with
    one function.

    [:octicons-arrow-right-24: Your own backends](guides/custom-backends.md)

</div>

## How a request flows

```mermaid
flowchart LR
    A[Agent] -->|search_tools| S[ToolScout MCP server]
    S --> L{Login, limits,<br>your middleware}
    L --> R[Search approved tools<br>this caller may use]
    R -->|5 tools + parameters| A
    A -->|call_tool| S
    S --> C{Approved? Unchanged?<br>Role? Arguments?}
    C -->|reads| W[Run in a separate process]
    C -->|writes| P[Wait for a person]
    P -->|toolscout approve| W
    W -->|result| A
```

## Explain it in one breath

> Agents break down when you hand them hundreds of tools. ToolScout reads your Python code without running it,
> lets you approve which functions agents may use, and gives the agent a search tool to find the right one when it
> needs it. Anything that changes data waits for a human, and your app's own login decides who may do what.

<div class="grid cards" markdown>

-   **New here?** Install it and run the example in five minutes.

    [:octicons-arrow-right-24: Quickstart](getting-started/quickstart.md)

-   **Have an app?** Add ToolScout to FastAPI with your own login.

    [:octicons-arrow-right-24: FastAPI guide](getting-started/fastapi-app.md)

-   **Is it for you?** Six use cases with code, and when not to use it.

    [:octicons-arrow-right-24: Use cases](use-cases.md)

-   **Going live?** HTTPS, secrets, processes, monitoring, CI.

    [:octicons-arrow-right-24: Production checklist](guides/production.md)

</div>
