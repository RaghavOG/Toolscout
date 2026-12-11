# Limits

Every request an agent makes goes through these in order:

`who are you → within your limits? → your checks → may you use this tool, are the arguments right, does it need
approval? → run → record`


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
- **A user** is the `user_id` your [login](authentication.md) gives, or the name in a signed token; a new token does not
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

Several server processes need a shared counter: see
[your own backends](custom-backends.md#several-server-processes). To run your own checks on every request, see
[middleware](middleware.md).
