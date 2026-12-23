# Architecture

The parts and how a request moves through them. For how and why each feature was built, see
[system design](system-design.md).

## Components

```mermaid
flowchart TB
    subgraph Code["Your project"]
        F["Python functions<br>marked @tool"]
        CFG["toolscout.toml"]
        M["toolscout.tools.json<br>(approved tools)"]
    end
    subgraph Offline["Setup time (command line)"]
        SC["Scanner + effects<br>(ast, nothing runs)"]
        RV["Review page / allow"]
        IX["Index: embeddings,<br>example requests"]
    end
    subgraph Server["ToolScout server"]
        G["HTTP guard<br>origin, login, size"]
        H["Request pipeline<br>limits, middleware"]
        S["Search"]
        R["Runner<br>approval, hash, arguments"]
        ST[("State<br>calls, audit, revocations")]
    end
    W["Worker process<br>runs one function"]
    A["Agent / MCP client"]

    F --> SC --> M
    M --> RV --> M
    M --> IX
    A <--> G --> H
    H --> S
    H --> R
    R --> ST
    R --> W
    CFG -.-> SC & G & H & S & R
```

| Part | Runs | Job |
|---|---|---|
| Scanner | `sync` | Reads source with `ast`; builds parameter schemas, detects effects, hashes code |
| Review / `allow` | You | Marks tools approved in `toolscout.tools.json` |
| Index | `sync`, `allow`, server start | Embeds tools and example requests; builds keyword index |
| HTTP guard | Each HTTP request | Origin check, login, request size |
| Pipeline | Each MCP request | Rate and concurrency limits, your middleware |
| Search | `search_tools` | Ranks approved tools this caller may use |
| Runner | `call_tool` | Checks approval, code hash, role, danger, arguments; runs or queues |
| Worker | Each call | A new Python process that runs one function |
| State | Calls, approvals | Pending calls, results, audit log, revocations (SQLite or yours) |

## The request pipeline

Every request over HTTP passes these steps in order. The first refusal ends it.

```mermaid
flowchart LR
    O["Origin<br>allowed?"] -->|403| X1((stop))
    O --> L["Who is calling?<br>your login / token"]
    L -->|401| X2((stop))
    L --> Z["Request<br>size"]
    Z -->|413| X3((stop))
    Z --> RL["Rate limit<br>per caller"]
    RL -->|"Too many requests"| X4((stop))
    RL --> MW["Your middleware"]
    MW -->|Refused| X5((stop))
    MW --> TS["ToolScout checks:<br>approved, unchanged,<br>role, dangerous,<br>arguments"]
    TS -->|"Tool not available"| X6((stop))
    TS --> RUN["Run, or queue<br>for a person"]
    RUN --> LOG["Audit log"]
```

Over **stdio** the first four steps do not apply: the agent runs on your computer, as you. Your middleware and
ToolScout's own checks always run.

## Running a tool

```mermaid
sequenceDiagram
    participant S as Server
    participant W as Worker process
    S->>S: approved? code hash unchanged? role? arguments match schema?
    alt tool changes data
        S->>S: store pending call (expires in 1 h)
        Note over S: a person approves it
    end
    S->>W: start python -m toolscout.worker (timeout, your env minus secrets)
    W->>W: read the file, check its hash again, run the same bytes
    W->>W: fill in Caller, call the function (async allowed)
    W-->>S: JSON result, written to a file
    S->>S: audit: started, succeeded / failed
```

Why a separate process per call:

- A crash, `sys.exit` or memory leak in a tool cannot take the server down.
- The time limit is enforced by ending the process.
- Tool code never sees ToolScout's own secrets (`TOOLSCOUT_TOKEN`, `TOOLSCOUT_SECRET`, and names you list).
- Output printed by the tool cannot be confused with its result.

The cost is about 250 ms to start Python each call. It is **isolation, not a sandbox**: the process has the
server user's full access. See the [security model](security-model.md).

## What is stored where

| File | Holds | Lose it and |
|---|---|---|
| `toolscout.tools.json` | Tools, schemas, effects, hashes, approval | Every tool goes back to review |
| `toolscout.toml` | Settings | Defaults apply |
| `.toolscout/state.db` | Pending calls and results, audit log, revocations | Pending calls and history are gone; revoked tokens work again |
| `.toolscout/index.db` | Embeddings of tools and examples | Rebuilt on next search |
| `.toolscout/examples.json` | Example requests written by a model | Written again |

## Code map

| Module | Job |
|---|---|
| `sdk.py` | `@tool`, `Caller`, `Refused`, `ToolRequest`: what your code imports |
| `scanner.py` | Reads source code and builds each parameter schema |
| `effects.py` | Call tree and detected effects |
| `registry.py` | The tool list: approval, change detection, roles, dangerous tools |
| `index.py` | Keyword and vector search, caches, numpy acceleration |
| `embeddings.py`, `rerank.py`, `examples.py` | Model-backed parts of search, all off by default |
| `server.py` | The four MCP tools and the request pipeline |
| `web.py` | `mount()`, the HTTP guard, login handling |
| `auth.py`, `logins.py` | Signed tokens and revocation; ready-made logins |
| `limits.py`, `middleware.py` | Limits; your checks |
| `runner.py`, `worker.py` | Checking and running calls |
| `state.py` | Calls, audit log, revocations |
| `review.py`, `readiness.py`, `cli.py` | Review page and waiting calls, `toolscout check`, command line |

## Design choices

**Static analysis, not imports.** Importing user code to inspect it would run it, before anyone approved it.
Reading the syntax tree is safe and fast, at the cost of missing effects decided at run time.

**Approval is tied to code.** An approval names a hash of the function's file and every project file it imports.
Any change to behaviour, even in a helper, sends the tool back to review. Docstring edits do not.

**Four fixed tools.** Agents always see the same small interface, so prompts and clients never change as tools
are added.

**Everything replaceable, nothing required.** Search, models, storage, login and limits each accept your own
function; the defaults need no services and send nothing anywhere.
