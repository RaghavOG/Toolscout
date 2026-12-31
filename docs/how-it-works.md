---
hide:
  - navigation
---

# How it works

Every flow in ToolScout, end to end, in the order you meet them.

## The whole thing

```mermaid
flowchart TB
    subgraph you["You, once per change"]
        F["@tool functions"] --> SY["toolscout sync"] --> RV["toolscout review"]
    end
    RV --> M[("toolscout.tools.json<br>approved tools")]
    subgraph run["At run time"]
        A["Agent"] <--> S["ToolScout<br>MCP server"]
        S --> W["Worker process"]
        S --> DB[("state.db<br>calls, audit log")]
    end
    M --> S
    P["A person"] -->|approves writes| S
```

## 1. Reading your code (`sync`)

Nothing is imported or run. The source is parsed with Python's `ast` module.

```mermaid
flowchart TD
    A["Every .py file in the project"] --> B["Find functions marked @tool"]
    B --> C["Type hints become<br>a JSON schema"]
    B --> D["Follow the call tree:<br>writes, deletes, processes, eval"]
    B --> E["Hash the file and every<br>project file it imports"]
    C & D & E --> F{"Compared with the<br>saved list"}
    F -->|new| P["pending"]
    F -->|"code or settings changed"| P
    F -->|"only the docstring changed"| K["approval kept"]
    F -->|"function gone"| R["removed"]
    F -->|"file cannot be parsed"| X["switched off until fixed"]
```

More: [reading code without running it](concepts/static-analysis.md).

## 2. Approving a tool

```mermaid
stateDiagram-v2
    direction LR
    [*] --> pending: sync
    pending --> approved: you approve
    pending --> blocked: you block
    approved --> pending: code changed
    approved --> blocked: you block
    blocked --> approved: you allow
    approved --> [*]: function removed
```

After approval the tool is indexed for search:

```mermaid
flowchart LR
    A["Approved tools"] --> K["Keyword index"]
    A --> X{"Example requests on?"}
    X -->|yes| G["A model writes how<br>people might ask"]
    A --> V{"Embeddings on?"}
    G --> V
    V -->|yes| I[("index.db<br>vectors")]
```

## 3. An agent connects

```mermaid
flowchart TD
    A["Agent / MCP client"] --> T{"How?"}
    T -->|stdio| L["Runs on your computer, as you"]
    T -->|HTTP| O{"Allowed origin?"}
    O -->|no| E1["403"]
    O -->|yes| W{"Who is calling?"}
    W -->|"your authenticate()"| C["Caller: user and roles"]
    W -->|"signed token"| C
    W -->|"shared token"| N["Let in, nobody identified"]
    W -->|"not accepted"| E2["401"]
    C & N --> Z{"Request too large?"}
    Z -->|yes| E3["413"]
    Z -->|no| OK["Four tools:<br>search_tools, load_tool,<br>call_tool, get_call"]
    L --> OK
```

More: [who may connect](guides/authentication.md).

## 4. Every request

```mermaid
flowchart LR
    R["Request"] --> RL{"Within rate<br>limits?"}
    RL -->|no| X1["Too many requests"]
    RL -->|yes| CL{"Free slot to<br>run a call?"}
    CL -->|no| X2["Wait for one to finish"]
    CL -->|yes| MW{"Your middleware"}
    MW -->|refuses| X3["Refused"]
    MW -->|proceed| TS["ToolScout's own checks"]
```

Rate and concurrency limits apply over HTTP. Middleware and ToolScout's checks always run.

## 5. Search

```mermaid
flowchart LR
    Q["search_tools(query)"] --> F["Only approved tools<br>this caller may use"]
    F --> V{"Vectors on?"}
    V -->|yes| E["Compare meaning<br>with each tool"]
    V -->|"no, or the model is down"| K["Keyword ranking"]
    E --> R{"Rerank on?"}
    K --> R
    R -->|yes| M["A model reorders<br>the top results"] --> T["Best 5, with parameters"]
    R -->|no| T
```

More: [how search works](concepts/search.md).

## 6. Calling a tool

```mermaid
flowchart TD
    C["call_tool(id, arguments)"] --> A{"Approved, and may this<br>caller use it?"}
    A -->|no| N["Tool not available"]
    A -->|yes| H{"Code still matches<br>what was approved?"}
    H -->|no| S["Run sync again"]
    H -->|yes| G{"Arguments match<br>the schema?"}
    G -->|no| B["Bad arguments"]
    G -->|yes| W{"Changes data?"}
    W -->|no| R["Run now"] --> D["done"]
    W -->|yes| Q["pending_approval + call_id"]
```

A dangerous tool is also hidden from anyone connected over HTTP, unless you list it.

## 7. A write waits for a person

```mermaid
sequenceDiagram
    actor U as User
    participant A as Agent
    participant T as ToolScout
    actor P as Approver
    U->>A: Refund order 1003
    A->>T: call_tool(refund_order)
    T-->>A: pending_approval, call_id
    A-->>U: Waiting for approval
    P->>T: toolscout pending
    P->>T: toolscout approve call_id --by priya
    T->>T: revoked? code unchanged? claim the call
    T->>T: run it, once
    A->>T: get_call(call_id)
    T-->>A: done, with the result
    A-->>U: Refunded
```

```mermaid
stateDiagram-v2
    direction LR
    [*] --> pending
    pending --> running: approve
    pending --> denied: deny
    pending --> expired: an hour passes
    running --> done
    running --> failed
```

## 8. Running the function

```mermaid
sequenceDiagram
    participant S as Server
    participant W as New Python process
    S->>S: audit "started"
    S->>W: request on stdin, secrets removed from the environment
    W->>W: check the hash again, run those same bytes
    W->>W: fill in Caller from your login
    W-->>S: JSON result in a file
    S->>S: check size, audit "succeeded" or "failed"
    Note over S,W: A time limit ends the process
```

This is isolation from the server, **not a sandbox**.

## 9. When your code changes

```mermaid
flowchart LR
    E["You edit a tool<br>or a helper it imports"] --> C["Next call: hash differs"]
    C --> X["Refused: run sync"]
    X --> S["toolscout sync"] --> P["pending"] --> R["toolscout review"] --> O["Served again"]
```

## 10. Taking access away

```mermaid
flowchart LR
    R["toolscout token revoke"] --> DB[("state.db")]
    DB --> N["Next request with that token: 401"]
    DB --> W["Their waiting calls<br>can no longer be approved"]
```

## What is kept on disk

```mermaid
flowchart TB
    subgraph git["Commit these"]
        T["toolscout.toml<br>settings"]
        J["toolscout.tools.json<br>tools and approvals"]
    end
    subgraph local[".toolscout/ (keep out of git)"]
        S[("state.db<br>calls, audit log, revocations")]
        I[("index.db<br>vectors")]
        E["examples.json"]
    end
```

Next: [quickstart](getting-started/quickstart.md), or [system design](concepts/system-design.md) for why each part
was built this way.
