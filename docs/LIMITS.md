# Limits and your own checks

Every request an agent makes goes through these in order:

`who are you → within your limits? → your checks → may you use this tool, are the arguments right, does it need
approval? → run → record`

## Limits

On by default for ToolScout's HTTP route (`toolscout.mount` and `mcp --transport http`):

```toml
[limits]
calls_per_minute = 60     # requests from one user in any 60 seconds
calls_per_day = 2000      # and in any 24 hours
concurrent_calls = 4      # their tools running at the same moment
max_request_kb = 64       # size of one request
backend = "memory"        # or "module:factory"
per_caller = ""           # or "module:function", see below
```

`0` switches that limit off. You can turn every limit off; `toolscout check` will remind you.

- **A request** is one `search_tools`, `load_tool`, `call_tool` or `get_call`. Finding, loading and calling one
  tool is three, so 60 a minute is about 20 tasks.
- **A user** is the `user_id` your [login](ACCESS.md) gives, or the name in a signed token; a new token does not
  start a new count. With `"shared"` or `"none"` **everyone together** is one user, so raise the numbers if several
  people use it.
- Over the limit, the agent is told how many seconds to wait. A refused request is not counted.
- A request that is too large gets HTTP 413.
- Local connections (stdio) and your own server through `toolscout.register` are not limited.

### Different limits for different callers

Paying customers, staff or a batch job may need more. Write a function that gets the `Caller` (or `None` when
nobody is identified) and returns the limits to change, or `None` for the defaults:

```python
def limits_for(caller):
    if caller and caller.has_role("premium"):
        return {"calls_per_minute": 300, "calls_per_day": 20000, "concurrent_calls": 8}
    if caller and caller.has_role("batch"):
        return {"calls_per_minute": 0}      # no per-minute limit
    return None
```

Name it in `[limits] per_caller = "myapp.limits:limits_for"`, or pass it as
`toolscout.mount(app, limits_for=limits_for)`. Only `calls_per_minute`, `calls_per_day` and `concurrent_calls` can
change per caller, as whole numbers of 0 or more. If the function raises or returns anything else, the request is
refused and the error is logged.

### Several server processes

Counts are held in the server's memory: they start again on restart, and each server process counts separately.
For several servers, supply shared counting:

```python
def factory(root):
    return RedisCounts()          # your class

class RedisCounts:
    def take(self, key: str, rules: list[tuple[int, int]]) -> float:
        """rules are (most requests, within seconds). If every rule allows one more, count it and return 0.
        Otherwise count nothing and return the seconds to wait. Must be atomic."""
```

If it raises, requests are refused until it works again. `concurrent_calls` is always counted per process.
No Redis version is included.

## Your own checks (middleware)

Name them in `toolscout.toml`, or pass them in code with `toolscout.mount(app, middleware=[office_hours])` or
`toolscout.register(mcp, middleware=[...])`. Those given in code run after the ones in the file.

```toml
[middleware]
use = ["my_checks:office_hours", "my_checks:record"]
```

```python
import datetime
import logging

from toolscout import Refused, ToolRequest

def office_hours(request: ToolRequest, proceed):
    if request.action == "call" and not 9 <= datetime.datetime.now().hour < 18:
        raise Refused("Tools run between 9 and 18.")
    return proceed()

def record(request: ToolRequest, proceed):
    outcome = "failed"
    try:
        result = proceed()
        outcome = "ok"
        return result
    finally:
        user = request.caller.user_id if request.caller else "-"
        logging.getLogger("audit").info("%s %s %s %s", user, request.action, request.tool_id, outcome)
```

`request` has `action` (`"search"`, `"load"`, `"call"` or `"status"`), `caller` (or `None`), `tool_id`,
`arguments`, `query` and `call_id`.

- Call `proceed()` once to carry on; it returns the answer, which you may change (to hide a field, say).
- Raise `Refused("reason")` to say no; the agent sees the reason.
- Any other error also refuses; the agent is told nothing about it and the details go to the server log.
- **Catch your own errors in code that runs after `proceed()`.** The tool has already run by then, but the agent
  would be told the request failed and might try again.
- Changing `request` does not change what runs.
- The first listed is outermost. They must be ordinary functions, not `async`.
- Restart the server after changing them. A name that cannot be loaded stops it starting.

Checks run for local connections too. They do not run for `toolscout approve` on the command line, or for
requests stopped earlier (bad token, over the limit, too large).

They run inside the server process and are **as trusted as any code there**. ToolScout's own checks happen inside
`proceed()`, so refusing is the safe direction; but do not install a check you have not read.
