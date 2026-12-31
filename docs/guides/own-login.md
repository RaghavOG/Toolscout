# Your own login

The recommended mode for any app that already knows who its users are. Write one function. It gets the incoming request and says who is calling:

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

The address is the one your web server reports. Do not let it take that from `X-Forwarded-For` sent by anyone
(uvicorn `--forwarded-allow-ips "*"`), or a stranger can claim to be the gateway.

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

## Testing it

`toolscout check` loads the function named in `[auth] mode` and reports a problem if it cannot be imported. To test
the behaviour, call it with a Starlette request:

```python
from starlette.requests import Request

def request_with(headers: dict) -> Request:
    return Request({"type": "http", "method": "POST", "path": "/mcp/", "client": ("127.0.0.1", 1),
                    "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})

def test_unknown_key_is_refused():
    assert authenticate(request_with({"authorization": "Bearer wrong"})) is None
```

## A full example

The [FastAPI guide](../getting-started/fastapi-app.md) builds a login on an app's own users table, with hashed API
keys and per-role limits.

Next: [roles and record ownership](roles.md).
