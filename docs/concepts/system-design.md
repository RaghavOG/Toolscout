# System design

How ToolScout is built, feature by feature: the problem each part solves, how it works, why it was done that way,
and where it stops. For a one-page picture, read [architecture](architecture.md) first.

## The problem and the requirements

A company has hundreds of Python functions and wants AI agents to use them. Three things go wrong:

1. **Too many tools.** Every tool's description is sent with every request. At 100 tools that was 7,742 prompt
   tokens, the agent picked the wrong tool a quarter of the time, and the OpenAI API refuses more than 128 tools.
2. **No control.** A model can be talked into things by what it reads, so it must not decide alone to change data.
3. **No identity.** A tool called by an agent has to know which person the agent is working for.

| It must | It must not |
|---|---|
| Offer any number of functions through one small interface | Run project code before a person has approved it |
| Let a person decide which functions agents may use | Keep running a function whose code changed after that decision |
| Hold every change until a person agrees | Let the agent approve its own request |
| Know who is calling, using the login the app already has | Trust anything the agent says about who it is |
| Work with no other services: no database server, no API key | Send anything to another company unless switched on |

## The whole system

```mermaid
flowchart LR
    subgraph Setup["Setup: a person at a terminal"]
        direction TB
        SY["sync<br>scanner.py, effects.py"] --> MF["toolscout.tools.json"]
        RE["review / allow"] --> MF
    end
    subgraph Serve["Serving: one long-running process"]
        direction TB
        GU["HTTP guard<br>web.py"] --> PI["Limits, middleware<br>limits.py, middleware.py"]
        PI --> SE["Search<br>index.py"]
        PI --> RU["Runner<br>runner.py"]
    end
    AG["Agent"] <-->|MCP| GU
    MF --> SE & RU
    RU --> WO["Worker: one new<br>process per call"]
    RU <--> DB[("state.db<br>calls, audit log")]
    PE["Person"] -->|approve| DB
```

The design splits into two halves that share **one file**, `toolscout.tools.json`. Setup writes it; serving only reads
it. That file is the contract: if a function is not in it as approved, with a matching hash, it does not exist for
agents. Because it is plain JSON in git, an approval is reviewed like any other code change.

## Feature 1: four tools instead of hundreds

**Problem.** The cost of describing tools grows with their number.

**How.** The server registers four MCP tools: `search_tools`, `load_tool`, `call_tool` and `get_call`. The agent
describes what it needs, gets the best five functions *with their parameters*, and calls one. The
prompt is the same size with 10 functions or 10,000.

**Decisions.**

- *Results include parameters.* The first version returned names only, so every task took three round trips: search,
  load, call. Now it takes two.
- *The server sends instructions.* Agents often explained how to do something instead of doing it. With instructions,
  and parameters in the results, "answered in words instead" fell from 26 to 11 of 100 at 1,000 tools.
- *With five tools or fewer, all are returned*, best first, because the agent can judge a handful itself.

**Where it stops.** Searching is an extra step. With about 20 tools or fewer, loading them all is simpler and faster.

## Feature 2: finding tools without running any code

**Problem.** The usual way to discover functions is to import the project. Importing runs it.

**How** (`scanner.py`). Each `.py` file is parsed into a syntax tree with Python's `ast` module. The scanner looks for
top-level functions decorated with `toolscout.tool`, and reads:

- the docstring, which becomes the description;
- the type hints, which become a JSON Schema;
- the decorator's settings, which must be plain values. `@tool(**settings)` is refused, because a setting the
  scanner cannot read might have been the one that restricts the tool.

**Decisions.**

- *Refuse rather than guess.* A function defined twice in one file, a marked method, or an unsupported type is
  reported as a problem and not offered.
- *Skip environments by what they are.* Any folder holding a `pyvenv.cfg` is a virtual environment, whatever its
  name, and is never entered.

## Feature 3: detecting what a function touches

**Problem.** People forget to label functions that change data. The review has to show what a function really does.

**How** (`effects.py`). Starting at the tool, it walks the syntax tree and follows calls into other project functions.

```mermaid
flowchart LR
    T["Tool"] --> N["For every call:<br>what is its full name?"]
    N --> A["A known name<br>os.remove, subprocess.run"] --> E["Record the effect"]
    N --> B["A project function"] --> F["Follow it"] --> N
    N --> C["An installed library"] --> G["Judge by the name:<br>Refund.create = write"]
```

Working out the full name is the hard part, because real code is indirect:

| The code says | What has to be understood |
|---|---|
| `with httpx.Client() as c: c.post(...)` | `c` was made by `httpx.Client`, so this is a network write |
| `self.http.put(...)` | What `__init__` stored in `self.http` |
| `from shop import refund` where `shop/__init__.py` imports it from elsewhere | Follow the import to the real file |
| `Repo(path)` | Runs `Repo.__init__`, and its parents' |
| `map(os.remove, paths)`, `ACTIONS[name](x)` | A function handed on is probably called |
| `execute(sql)` | Look at what `sql` was set to; anything but one plain `SELECT` counts as a write |
| `repo.save()` where `repo` is unknown | Match every project class with a `save` method |

**Decisions.**

- *When unsure, say write.* A false alarm costs a person one click. A missed write costs data.
- *Each function is read once.* Effects are cached per function, and the tool's result is the union of everything it
  can reach. An earlier version walked every path, which doubles with each layer of helpers: it did not finish a real
  468-function project ([datasette](https://github.com/simonw/datasette)) in 60 seconds. This one takes about 4.

**Where it stops.** It is a heuristic, not proof. What an installed library does inside is not read, and a method
chosen at run time can be missed. That is why a person reviews, and why `writes=True` exists.
[What it detects](static-analysis.md).

## Feature 4: approval tied to the exact code

**Problem.** "Approved" means nothing if the code can change afterwards.

**How** (`registry.py`). An approval stores a SHA-256 hash of the tool's file and of every project file it imports,
directly or not. The hash is taken from the syntax tree, not the text, so comments and formatting do not
matter, and neither do tool docstrings. It is checked three times:

1. when `call_tool` arrives;
2. again when a person approves a waiting call;
3. in the worker, on the bytes it is about to run, so the file cannot be swapped in between.

**Decisions.**

- *A project's own tree format.* Python's `ast.dump` prints the same code differently in 3.12 and 3.13, so a tool
  approved on a laptop looked changed on a server with another version. ToolScout writes the tree out itself.
- *Fail closed.* A server whose files do not match refuses the tool. It never runs unreviewed code.

**Where it stops.** Installed libraries, data files and dynamic imports are not hashed.

## Feature 5: changes wait for a person

**Problem.** An agent that read "refund everyone" in an email must not be able to do it.

**How** (`runner.py`, `state.py`). A call to a tool that changes data is not run. It is stored, and the agent gets a
`call_id`.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> pending: call_tool
    pending --> running: a person approves
    pending --> denied: a person denies
    pending --> expired: nobody acts for an hour
    running --> done: the function returned
    running --> failed: error, time limit, code changed, interrupted
```

**Decisions.**

- *At most once.* Approving is one SQL statement:
  `UPDATE calls SET status='running' WHERE id=? AND status='pending'`. SQLite lets one writer in at a time, so when
  two people approve at once, only one update changes a row and only that one runs.
- *No approve tool over MCP.* Approving happens on the command line or the review page, which the agent does not have.
- *Dangerous is stricter than write.* Deletes, processes and `eval` are not even offered over HTTP unless named.
- *At most once, not exactly once.* If the machine dies while a call runs, ToolScout does not run it again, because a
  refund may already have gone out.

## Feature 6: one process per call

**Problem.** A tool that crashes, hangs or leaks memory must not take the server with it.

**How** (`runner.py`, `worker.py`). Each call starts `python -m toolscout.worker`. The request goes in on standard
input. The answer comes back **in a file**, so nothing the function prints can be mistaken for its result. The parent
enforces the time limit and size limit, and removes ToolScout's own secrets from the environment.

**Decisions.**

- *A new process, not a pool.* A pool saves about 250 ms, but one call could leave something behind for the next
  user's call. Clean beats fast here.
- *Errors are split.* The agent gets the error's type and message; the full traceback goes to the server's log.

**Where it stops.** It is isolation, not a sandbox. Tool code has the server user's file and network access.

## Feature 7: search

**Problem.** People say "my customer paid twice"; the function is called `refund_duplicate_payment`.

**How** (`index.py`, `embeddings.py`, `examples.py`, `rerank.py`). Four layers, each optional except the first:

| Layer | Idea | Top 5, plain / vague requests |
|---|---|---|
| Keywords (BM25 in SQLite) | Shared words, rare ones count more | 88.5% / 16% |
| Vectors | Compare meaning, by cosine similarity | 94.5% / 51.5% |
| + example requests | Each tool also stores ways people ask for it | **98.5% / 66%** |
| + reranking | A model reorders the top 20 | 99.5% / 67.5% |

A tool's score is the average of its description's similarity and its best example's.

**Decisions, each settled by measuring.**

- *Average, not best match.* Taking the better of the two helped vague requests (59.5%) and hurt plain ones.
- *Vectors alone, not mixed with keywords.* Mixing the rankings scored worse.
- *No vector database.* A thousand tools take 6 MB, or about 37 MB with examples. Comparing them all in memory with numpy is quick; the
  time goes on the embedding request. You can still [plug one in](../guides/custom-backends.md).
- *Filter first, then rank.* Tools the caller may not use are removed before the list is cut to five, so they neither
  leak nor push out allowed ones.

**Caching.** Tool vectors are stored in `index.db`, keyed by a hash of the text, so only new wording is embedded.
In memory they last until `toolscout.tools.json` changes; the server checks the file's time, size and number on each
search, which is why `toolscout block` works at once without a restart. The last 256 requests are remembered too.

**If the embedding service is down**, search falls back to keywords and tries again after 10 seconds.

## Feature 8: your own login

**Problem.** Every company logs people in differently. Another user system is the last thing anyone wants.

**How** (`web.py`, `auth.py`, `logins.py`). You supply one function: it gets the request and returns a `Caller`, or
`None` to refuse. ToolScout wraps it as middleware around the MCP app.

The caller reaches your function through a parameter:

```python
@tool(roles=["member"])
def my_orders(caller: Caller) -> list: ...
```

The scanner leaves `caller` out of the schema, so the agent never sees it; if the agent sends one anyway, the call is
refused as an unknown argument. The server fills it in from the login. **Identity never passes through the model.**

**Decisions.**

- *Built-in choices for when there is no login:* API keys, a gateway's header, one shared token, or signed tokens
  (JWT, HS256). The algorithm is fixed in code and never read from the token.
- *A broken login refuses.* An exception in your function is a 500, never a pass.
- *Hidden and missing look the same.* A tool the caller may not use gives the same error as one that does not exist.
- *No sessions when callers are identified.* Each request stands alone, so any server can answer it.

## Feature 9: limits

**Problem.** An agent in a loop can make thousands of calls.

**How** (`limits.py`). A **sliding window log**: for each caller, a sorted list of request times. To check "60 a minute",
binary search for the first time inside the last minute and count from there. If full, the answer says how many
seconds to wait. A separate counter limits calls running at once.

**Decisions.**

- *Sliding, not fixed windows.* With fixed windows a caller can send 60 at 11:59:59 and 60 more at 12:00:00.
- *The cost is memory:* one number per request, at most `calls_per_day` for each caller.
- *One method to replace.* `take(key, rules)` is all a shared counter, such as Redis, needs to provide.

## Feature 10: your own checks

**How** (`middleware.py`). Functions shaped `f(request, proceed)`, nested like layers of an onion. Each can refuse,
record, or carry on. `proceed()` can be called only once, or a write could be queued twice. They receive a *copy* of
the arguments, so what runs is always what the agent sent.

## Data model

```mermaid
erDiagram
    CALLS {
        text id PK "16 random hex characters"
        text tool_id
        text arguments "JSON"
        text code "hashes at the time of asking"
        text status "pending, running, done, failed, denied"
        text answer "JSON"
        real created
        text caller "who asked: id, roles, token"
    }
    AUDIT {
        real at
        text event "requested, approved, started, ..."
        text tool_id
        text call_id
        text user
    }
    REVOKED {
        text key PK "user:asha or token:9f2c"
        real at
    }
    CALLS ||--o{ AUDIT : "call_id"
```

The audit log has no arguments or results, so it can be kept longer and shown to more people than `calls`.

## When something fails

| What fails | What happens |
|---|---|
| Embedding or reranking service | Keyword search, or the order before reranking; a warning in the log |
| Your login, limits or middleware function | The request is refused |
| A tool crashes, hangs or returns too much | That call fails; the server carries on |
| Approval is interrupted | The call is marked failed. If the process was killed outright, it shows as failed once `[run] approval_expiry` and `timeout` have passed |
| A source file no longer parses | Its tools are switched off, not forgotten |
| `toolscout.tools.json` is damaged | Every request is refused until it is restored from git |
| Two people approve at once | One wins; the other is told it is already handled |

## Growing

| Size | What to change |
|---|---|
| Up to a few hundred tools, one server | Nothing |
| Thousands of tools | Vectors, example requests, `toolscout[fast]` |
| Several server processes | A shared limit counter |
| Several machines | A shared limit counter and a shared [call store](../guides/custom-backends.md) |

The first bottleneck is starting a Python process for each call: about 250 ms and one processor core while it starts.
The per-caller limit on running calls (4) keeps one caller from using all of it.

## What was chosen, and what it cost

| Choice | Instead of | Gained | Gave up |
|---|---|---|---|
| Read the syntax tree | Import the code | Nothing runs before approval | Effects decided at run time |
| Approval in a git file | Approval in a database | Reviewed and versioned with the code | A deploy to approve a new tool |
| One process per call | Threads or a pool | Crash safety, a clean start | About 250 ms a call |
| SQLite | Postgres | Nothing to install | Several machines need your own store |
| A person approves writes | Rules decide | Safety against manipulated agents | Speed: changes are not immediate |
| False alarms over misses | The reverse | Fewer unreviewed writes | Some reads must be listed as trusted |

## How to explain it

> "ToolScout has two halves joined by one file. The setup half reads your code without running it, works out what each
> function touches, and records a person's approval together with a hash of the code. The serving half gives agents
> four tools: search, load, call, and check a call. When a call arrives it checks who is asking, whether the function
> is approved and unchanged, and whether it changes data. Reads run in a fresh process. Changes wait for a person."

Questions worth being ready for:

??? question "Why not just use a vector database?"
    Search is one part of ten. The vectors of a thousand tools fit in memory (6 MB, or about 37 MB with examples); a database would
    add a service to run and save almost nothing, because the time goes on embedding the request.

??? question "How do you make sure an approved call runs only once?"
    A conditional `UPDATE`: it moves the call from pending to running only if it is still pending. The database allows
    one writer at a time, so exactly one approver sees one row change.

??? question "Can static analysis be fooled?"
    Yes. It is there to help a person review and to catch forgotten labels, not to stop a hostile developer. Someone
    who can write code in your project can already do anything.

??? question "What would you build next?"
    A warm worker for tools marked read-only, to remove the 250 ms, and approvals by chat message. Both are additions
    at the runner; neither changes the design.
