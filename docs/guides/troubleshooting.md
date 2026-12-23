# Troubleshooting

Run `toolscout check` first: it finds most setup problems.

## Sync and approval

??? question "`sync` says *parameter 'x' needs a type hint* or *has an unsupported type*"
    Every parameter needs one of `str`, `int`, `float`, `bool`, `list`, `dict`, optionally `| None`. Use `str` for
    dates and enums and parse inside the function. See [writing tools](writing-tools.md).

??? question "`sync` says *@tool takes only writes=, roles=, dangerous= and examples=*"
    Settings must be written by name as plain values: `@tool(roles=["admin"])`, not `@tool(ROLES)` or
    `@tool(**settings)`.

??? question "My function is not found"
    It must be top level, marked with `@tool` or `@toolscout.tool`, and not under a skipped
    folder (`tests`, `build`, `dist`, `.venv`, or `[scan] exclude`).

??? question "A tool went back to *pending* though I only changed a helper"
    That is intended: approval covers every project file the tool imports. See
    [what counts as a change](../concepts/tool-lifecycle.md#what-counts-as-a-change).

??? question "Every tool went back to *pending* after an upgrade"
    0.3 hashes code in a new way, once. Run `toolscout sync`, look at the new effects, and approve again.

??? question "A tool that only reads waits for approval"
    Run `toolscout show ID` to see why. If it is a false alarm, add its id to `[approval] trusted`.

## Calls

??? question "*Tool not available: ID*"
    One of: not approved, blocked, the caller lacks its role, it needs a `Caller` but nobody is identified (stdio,
    `shared`, `none`), it is dangerous and this is HTTP, or the id is wrong. These look the same on purpose. Check
    with `toolscout list`.

??? question "*Tool code changed since approval, run sync*"
    The files on this server differ from what was approved. Run `toolscout sync`, review, approve, and deploy the
    updated `toolscout.tools.json` with the code.

??? question "*Tool failed: ModuleNotFoundError ...*"
    Tool code runs with `[run] python`. Point it at your project's interpreter, and make sure the module is
    importable from the project root.

??? question "*Tool took longer than 30 seconds*"
    Raise `[run] timeout`, or make the tool return sooner.

??? question "*No pending call* when approving"
    It was already approved or denied, or expired after `[run] approval_expiry` seconds.

## HTTP

??? question "401 for every request"
    Check the client sends `Authorization: Bearer ...`, that the server process has the token or secret variable
    set (a `.env` file is not read for these), and for your own login, test the function on its own.

??? question "403 *origin not allowed*"
    The client is a web page. Add its exact origin (`https://app.example.com`) to `[server] allowed_origins`.

??? question "The server refuses to start"
    It will not run open: set the token (24+ characters) or secret (32+), or fix the login named in `[auth] mode`.
    The message says which.

??? question "*Too many requests*"
    The caller passed `[limits]`. One task is two or three requests. Raise the limits, or give some callers more
    with [per-caller limits](limits.md).

## Search

??? question "The right tool is not found"
    Try `toolscout search "the user's words"`. Turn on embeddings, add `examples=[...]` in your users' words, and
    rewrite the first docstring line. See [better search](search-tuning.md).

??? question "*OPENAI_API_KEY is not set*"
    Put it in `.env` in the project folder, or in the environment. Without embeddings, search falls back to
    keywords.

## Windows

??? question "*An Application Control policy has blocked this file*"
    Some machines block new `.exe` files, including `toolscout.exe`. Use `python -m toolscout.cli` instead.
