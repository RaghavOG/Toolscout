# Middleware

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
