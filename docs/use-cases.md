# Use cases

Where ToolScout fits, with code you can copy. Every example is in
[`examples/use_cases`](https://github.com/RaghavOG/Toolscout/tree/main/examples/use_cases) and is run by the test suite.

| You want | Look at |
|---|---|
| Ask questions about your data in plain words | [Reports from your database](#reports-from-your-database) |
| An agent that helps on call, but cannot break things alone | [Operations](#operations) |
| An assistant for your customers, each seeing only their own data | [Inside your product](#an-assistant-inside-your-product) |
| An agent that can use Stripe, a CRM or another paid API | [Other companies' APIs](#other-companies-apis) |
| Your own scripts in Claude Code or Cursor | [Your own scripts](#your-own-scripts) |
| More than 128 functions behind one agent | [A large library of functions](#a-large-library-of-functions) |

## Reports from your database

**Who:** a team that keeps asking an engineer for numbers.
**Ask:** "How did we do in March?" "Who are our best customers?"

```python title="reports.py"
--8<-- "examples/use_cases/reports.py"
```

ToolScout sees `execute(sql)` with SQL it cannot read and assumes the worst, so these would wait for approval. You
know better, because the connection is opened read-only. Say so:

```toml title="toolscout.toml"
--8<-- "examples/use_cases/toolscout.toml"
```

**Why not let the model write SQL?** It would then choose what to read. Here it can only ask the questions you wrote.

## Operations

**Who:** engineers on call.
**Ask:** "Is the new checkout on?" "Turn it off, it is broken." "Pages show old prices."

```python title="operations.py"
--8<-- "examples/use_cases/operations.py"
```

| Tool | Detected | So |
|---|---|---|
| `feature_flags` | Nothing | Answers at once |
| `set_feature_flag` | `file-write` | Waits for a person |
| `run_job` | `process` | Waits, and is offered only to agents on your own computer, not over HTTP |

The job list is written in the code: the agent picks a name and can never pass a command.

## An assistant inside your product

**Who:** your customers, through a chat box in your app.
**Ask:** "What have I bought?" "I ordered this by mistake."

```python title="account.py"
--8<-- "examples/use_cases/account.py"
```

`caller` is filled in from [your own login](guides/own-login.md). The agent does not see that parameter and cannot set
it, so "show me Ben's orders" has nothing to work with. When Asha asks to cancel Ben's order, the call waits like any
other change, and approving it changes nothing: her id is part of the `WHERE`.

A complete app with a login, roles and limits: [add it to a FastAPI app](getting-started/fastapi-app.md).

## Other companies' APIs

**Who:** support and finance teams.
**Ask:** "This customer was charged twice."

```python title="billing.py"
--8<-- "examples/use_cases/billing.py"
```

ToolScout notices the `POST` in the helper and holds the call. Nothing is sent until a person has seen
`{"payment_id": "p1", "reason": "charged twice"}` and approved it.

With a vendor's own library the code is not read, only the function's name: `stripe.Refund.create(...)` counts as a
write. When a name gives nothing away, add `@tool(writes=True)`.

## Your own scripts

**Who:** one developer, no server.

```console
$ toolscout init --sample     # two small tools to start from
$ toolscout sync
$ toolscout review            # approve them in your browser
$ toolscout connect           # prints the settings for Claude Code, Cursor and others
```

Paste what `connect` prints. The agent can now use your functions, and changes appear on the review page for you to
approve.

## A large library of functions

**Who:** a platform team with hundreds of internal functions.

The OpenAI API refuses more than 128 tools in one request, and accuracy drops well before that. Behind ToolScout the
agent always sees four. Measured with `gpt-4o-mini` ([details](benchmarks.md)):

| | All tools loaded | ToolScout |
|---|---|---|
| 100 tools: right tool | 76% | 91% |
| 100 tools: tokens per task | 7,841 | 1,215 |
| 100 tools: time per task | 1.6 s | 3.9 s |
| 1,000 tools | Refused by the API | 81% right tool, plainly worded requests |

Start with `toolscout scan`, which lists functions you could offer and what each one touches.

## When not to use it

- **Fewer than about 20 tools, all reads.** Give them to the model directly. It is simpler and faster.
- **Tools not written in Python**, or already behind other MCP servers. ToolScout reads Python source.
- **Changes that must happen in seconds with nobody watching.** Writes wait for a person by design. You can mark a
  tool you have checked as [trusted](guides/approving-calls.md#which-calls-wait), but if most of your tools need that,
  this is the wrong shape.
- **Running code you do not trust.** Each call has its own process, but it is not a sandbox.
