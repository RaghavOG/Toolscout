# Who may connect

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
runs on your own computer as you: nobody is identified. See [where identity does not reach](#where-identity-does-not-reach).

```mermaid
flowchart TD
    Q{"Does your app already<br>log people in?"} -->|yes| OWN["Your own login<br>mode = &quot;module:function&quot;"]
    Q -->|no| P{"Do you need to tell<br>users apart?"}
    P -->|yes| SIG["Signed tokens<br>mode = &quot;signed&quot;"]
    P -->|no| T{"Only you, on<br>this computer?"}
    T -->|yes| NONE["No login<br>mode = &quot;none&quot;"]
    T -->|no| SH["One shared token<br>mode = &quot;shared&quot;"]
```

<div class="grid cards" markdown>

-   **[Your own login](own-login.md)**: a function that reads the request and returns a `Caller`. Session cookies,
    API keys, a gateway header, OAuth / OpenID Connect tokens.
-   **[Signed tokens](signed-tokens.md)**: built-in JWTs with a user and roles, and revocation.

</div>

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

## Next

- [Roles and record ownership](roles.md): what each caller may do.
- [Dangerous tools](dangerous-tools.md) and [approving calls](approving-calls.md).
- [Limits](limits.md), then run `toolscout check` and read [going to production](production.md).
