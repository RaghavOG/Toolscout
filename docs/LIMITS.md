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
```

`0` switches that limit off.

- **A request** is one `search_tools`, `load_tool`, `call_tool` or `get_call`. Finding, loading and calling one
  tool is three, so 60 a minute is about 20 tasks.
- **A user** is the name in a [signed token](ACCESS.md); a new token does not start a new count. With the shared
  token **everyone together** is one user, so raise the numbers if several people use it.
- Over the limit, the agent is told how many seconds to wait. A refused request is not counted.
- A request that is too large gets HTTP 413.
- Local connections (stdio) and your own server through `toolscout.register` are not limited.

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
