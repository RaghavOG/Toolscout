# Who may connect, and what they may do

Every app logs people in differently, and some have no login at all. So ToolScout does not decide how callers prove
who they are. You pick one of four ways, and the rest of ToolScout (roles, the caller parameter, per-user limits,
private results, who-asked records) works the same with each.

| `[auth] mode` | Who is calling | Use it when |
|---|---|---|
| `"none"` | Nobody is identified | Trying it out on your own computer. Only listens on this computer. |
| `"shared"` (default) | Nobody is identified | One trusted team or service shares one token |
| `"signed"` | The user and roles in a signed token (JWT) | You have no login, but need per-user access |
| `"module:function"`, or `mount(authenticate=...)` | Whatever your function says | **Your app already has a login** |

When nobody is identified, tools with `roles=[...]` or a `Caller` parameter are hidden and refused, and limits are
counted for everyone together.

All of this applies to the HTTP route (`toolscout.mount` and `toolscout mcp --transport http`). Over stdio the agent
runs on your own computer as you: nobody is identified. See [Where identity does not reach](#where-identity-does-not-reach).

## Use your app's own login

Write one function. It gets the incoming request and says who is calling:

```python
from toolscout import Caller, Refused

def authenticate(request):
    """request is a Starlette Request: headers, cookies, client address, path. Not the body."""
    session = my_sessions.get(request.cookies.get("session_id", ""))
    if session is None:
        return None                                  # 401: not logged in
    if session.user.suspended:
        raise Refused("Your account is suspended.")  # 401, with this message
    return Caller(session.user.id, roles=tuple(session.user.roles))
```

Then give it to ToolScout, in code:

```python
import toolscout

toolscout.mount(app, authenticate=authenticate)
```

or in `toolscout.toml`, which also works for `toolscout mcp --transport http`:

```toml
[auth]
mode = "myapp.login:authenticate"
```

What your function may return:

| Return | Means |
|---|---|
| `Caller("u42", roles=("member",))` | Let in, as this user with these roles |
| `"u42"` | Let in, as this user with no roles |
| `None` (or `False`, `""`) | Refused: HTTP 401 |
| raise `toolscout.Refused("message")` | Refused: HTTP 401, with your message |
| raise anything else | HTTP 500. Details go to the server log, never to the caller |
| anything else | Refused, and logged as a mistake |

- It may be `async def`. An ordinary function runs in a worker thread, so a slow database lookup does not hold up
  other requests.
- It runs for **every** HTTP request, before limits and before your middleware. Keep it fast, or cache.
- `Caller.user_id` is what limits, `get_call` ownership, `pending`, `log` and `token revoke --user` use. Make it
  stable and unique: a database id, not a display name.
- Anything your function accepts as proof (a cookie, an API key, a token from your identity provider), ToolScout
  accepts. Checking it properly is your function's job.

### Ready-made logins

`toolscout.logins` has two for common cases:

```python
from toolscout import Caller, logins

# Each caller has their own API key. Load them from your database or secret store, not from code.
toolscout.mount(app, authenticate=logins.api_keys({key_from_db: Caller("u42", ("member",)), ...}))

# A gateway or proxy (an API gateway, oauth2-proxy, your company SSO) has already logged the person in and puts
# their id in a header.
toolscout.mount(app, authenticate=logins.trusted_header("x-user-id", roles="x-user-roles",
                                                         from_addresses=("10.0.0.5",)))
```

`api_keys` compares keys in constant time and requires keys of at least 24 characters. `trusted_header` believes the
header **only** from the addresses you list, because anyone else could send it themselves. Use it only when nothing
but the gateway can reach the server.

### Tokens from an identity provider (OAuth, OpenID Connect)

If your users log in with Google, Microsoft Entra, Auth0, Okta or Keycloak, check their access token in your
function with that provider's library, or with PyJWT and the provider's public keys:

```python
import jwt

keys = jwt.PyJWKClient("https://YOUR-ISSUER/.well-known/jwks.json")

def authenticate(request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return None
    try:
        claims = jwt.decode(token, keys.get_signing_key_from_jwt(token).key, algorithms=["RS256"],
                            audience="YOUR-API", issuer="https://YOUR-ISSUER/")
    except jwt.InvalidTokenError:
        return None
    return Caller(claims["sub"], tuple(claims.get("roles", [])))
```

Always fix the algorithm list, the audience and the issuer.

## No login

```toml
[auth]
mode = "none"
```

Anyone who can reach the server can use every tool that needs no caller. `toolscout mcp --transport http` then
refuses to listen anywhere but this computer (`127.0.0.1`). If you `mount` it in your own app, keeping it private is
up to you.

## One shared token

```toml
[auth]
mode = "shared"
[server]
token_env = "TOOLSCOUT_TOKEN"   # the variable holding the token, at least 24 characters
```

Clients send `Authorization: Bearer <token>`. Simple, but everyone is the same caller: taking access from one person
means changing the token for everyone.

## Signed tokens (built in)

For when you have no login of your own but need to tell users apart.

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

Give someone a token:

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli token create --user asha --role member --expires 30d
```

The token is printed once and not stored. Repeat `--role` for several roles; `--expires` takes `15m`, `12h`, `30d`
(at most 366 days). It is a standard JWT signed with HS256: whoever holds it can **read** the user, roles and expiry
inside, but cannot change them. The algorithm is fixed by the server, never taken from the token.

If you want your own token format instead (a different algorithm, claims or issuer), use your own login above.

## Take access back

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli token revoke --user asha
```

- With signed tokens, `--user` cancels every token the user holds now (later ones work) and `--id` cancels one.
- With any mode that identifies people, `--user` also stops that user's calls **already waiting for approval**.
- With your own login, stop new requests in your own login system; ToolScout asks your function every time.

Revocations are kept with the call database (`.toolscout/state.db`, or your own store). Several servers need one
shared store.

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
  only available to identified callers.
- Import them exactly as `from toolscout import Caller, tool`, and write the settings out as plain values. If
  ToolScout cannot read them, the tool is left out and `sync` says why.
- Changing `roles` sends the tool back to review.

**ToolScout cannot know who owns a record.** A tool that takes `member_id`, `account_id` and the like must check it
against the caller itself. The review page and `toolscout check` warn when such a tool does not ask for the caller.

## Dangerous tools

Some tools should never be one prompt away from a stranger: deleting things, running commands, `eval`.

A tool is **dangerous** when the scanner detects an effect listed in `[approval] dangerous` (by default `delete`,
`process` and `dynamic`), or when you mark it:

```python
@tool(dangerous=True)
def mail_every_member(subject: str, body: str) -> str:
    """Send an email to every member."""
```

Dangerous tools:

1. **Are not offered over HTTP** at all, unless you name them:
   ```toml
   [approval]
   remote_dangerous = ["mail:mail_every_member"]
   ```
2. Always wait for a person before running, even if marked trusted.
3. Are labelled in `toolscout list`, on the review page and in `toolscout check`.

Over stdio (your own computer) they are offered, and still wait for approval. Change what counts with
`[approval] dangerous = [...]`; `@tool(dangerous=True)` always counts.

## Who may approve

Calls that change data wait until someone runs `toolscout approve <call_id>` (or `deny`). To stop people approving
their own requests:

```toml
[approval]
approver_must_differ = true
```

Then every approval must say who is approving, and it cannot be the person who asked:

```powershell
.\.venv\Scripts\python.exe -m toolscout.cli approve 3f2a... --by ravi
```

The approver's name is kept in the log. The command line trusts whoever can run it, so `--by` is a record and a
guard against mistakes, not proof of identity: only people trusted to approve should have access to the project and
its database.

## Calls and their results

`get_call` answers only the user who made the call; to anyone else the call does not exist. `pending` and `log` on
the command line show every call and who asked.

## Where identity does not reach

- **stdio**: the agent runs on your computer as you. Nobody is identified, so tools with roles or a `Caller` are
  closed, and limits do not apply.
- **`toolscout.register`** on a FastMCP server of your own: ToolScout cannot see how that server checks callers, so
  the same applies. Use `toolscout.mount` to get identity.
- **The command line** is for the project's owner and is not restricted.

## Who handles what

| ToolScout | You |
|---|---|
| Asks your login, or checks its own tokens | Your login being correct |
| Hides and refuses tools by role | Choosing roles |
| Keeps dangerous tools off HTTP | Naming the ones you really want there |
| Fills in the caller | Checking who owns each record |
| Keeps results with their caller | HTTPS in front of the server |

Next: [limits and your own checks](LIMITS.md). Before going live, run `toolscout check` and read
[PRODUCTION.md](PRODUCTION.md).
