# Users, roles and private results

By default the HTTP route has **one shared token**: it lets people in but cannot tell them apart. Signed mode gives
each user their own token.

| | Shared (default) | Signed |
|---|---|---|
| Who is calling | Unknown | The user and roles in the token |
| `@tool(roles=[...])` and `Caller` tools | Hidden and refused | Allowed by role |
| Take access from one person | Change the token for everyone | Revoke their token |

## Switch it on

In `toolscout.toml`:

```toml
[auth]
mode = "signed"
secret_env = "TOOLSCOUT_SECRET"   # the variable holding the signing secret
```

Make a secret once. This keeps it off the screen:

```powershell
$env:TOOLSCOUT_SECRET = .\.venv\Scripts\python.exe -m toolscout.cli token secret
```

That lasts for this terminal only. For a real server, keep the secret wherever you keep passwords and set the
variable when the server starts. **Anyone with the secret can make a token for any user and role.** Changing it
cancels every token. Use a different secret for each project.

## Give someone a token

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli token create --user asha --role member --expires 30d
```

The token is printed once and not stored. Repeat `--role` for several roles; `--expires` takes `15m`, `12h`, `30d`
(at most 366 days). The client sends it as `Authorization: Bearer <token>`.

It is a standard signed JWT (HS256). Whoever holds it can **read** the user name, roles and expiry inside, but
cannot change them.

## Take it back

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli token revoke --user asha
```

`--user` cancels every token that user holds now; tokens made afterwards work. `--id` cancels one token (its id is
shown when it is made). It takes effect on the next request, and that person's writes still waiting for approval can
no longer run.

Revocations are kept with the call database (`.toolscout/state.db`, or your own store). Deleting it brings revoked
tokens back until they expire. Several servers need one shared store.

## Say who may use a tool

```python
from toolscout import Caller, tool

@tool(roles=["member"])
def my_loans(caller: Caller) -> list:
    """The books I still have."""
    return loans_for(caller.user_id)

@tool(roles=["member", "librarian"])
def member_loans(member_id: int, caller: Caller) -> list:
    """The books one member still has."""
    if not caller.has_role("librarian") and str(member_id) != caller.user_id:
        raise PermissionError("not your record")
    return loans_for(member_id)
```

- `roles` lists who may use the tool; having **one** of them is enough. A tool you cannot use is not shown in search
  and looks the same as one that does not exist.
- ToolScout fills in a parameter annotated `Caller`. The agent never sees it and cannot set it. A tool with one is
  only available to signed callers, with or without `roles`.
- `caller.user_id` is the text given to `--user`.
- Import them exactly as `from toolscout import Caller, tool`, and write `roles` out as a list of text. If ToolScout
  cannot read a tool's settings, the tool is left out and `sync` says why.
- Changing `roles` sends the tool back to review.

**ToolScout cannot know who owns a record.** A tool that takes `member_id`, `account_id` and the like must check it
against the caller itself. The review page warns when such a tool does not ask for the caller.

## Calls and their results

`get_call` answers only the user who made the call; to anyone else the call does not exist. `pending` and `log` on
the command line show every call and who asked.

## Where identity does not reach

Signed tokens apply to the HTTP route (`toolscout.mount` and `mcp --transport http`). Over **stdio**, and on your
own server through `toolscout.register`, nobody is identified, so tools with `roles` or `Caller` are not available.
The command line is for the project's owner and is not restricted.

## Who handles what

| ToolScout | You |
|---|---|
| Checks tokens, expiry and revocation | Keeping the secret safe |
| Hides and refuses tools by role | Choosing roles and giving out tokens |
| Fills in the caller | Checking who owns each record |
| Keeps results with their caller | HTTPS in front of the server |

[Limits and your own checks](LIMITS.md) are separate. Not there yet: plugging in your own login, and requiring a
second person to approve dangerous calls. See [SECURITY.md](../SECURITY.md).
