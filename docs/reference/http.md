# HTTP responses

What the HTTP route (`toolscout.mount` or `toolscout mcp --transport http`) answers before a request reaches the
MCP server. Everything after that is an [MCP tool result or error](mcp-tools.md).

| Status | Body | When |
|---|---|---|
| 403 | `origin not allowed` | The request has an `Origin` header not in `[server] allowed_origins` |
| 401 | `unauthorized`, or your `Refused` message | No or wrong token, or your login returned `None` / raised `Refused`. Sent with `WWW-Authenticate: Bearer` |
| 413 | `request too large` | Body over `[limits] max_request_kb`, whatever `Content-Length` claims |
| 500 | A generic message | Your login raised something other than `Refused`; details are in the server log |
| 200 | MCP response | Everything else, including refusals inside MCP (rate limits, unknown tools) |

Checks run in that order: origin, login, size.

## Health check

`toolscout mcp --transport http` answers `GET /health` with `ok` and no login, for load balancers. It says only that the
process is running. A route added with `mount()` has none: use your app's own.

## Sending credentials

| `[auth] mode` | Client sends |
|---|---|
| `"shared"` | `Authorization: Bearer <TOOLSCOUT_TOKEN>` |
| `"signed"` | `Authorization: Bearer <token from toolscout token create>` |
| `logins.api_keys(...)` | `Authorization: Bearer <key>` (or the header you chose) |
| Your function | Whatever it reads: a cookie, a header, a bearer token |
| `"none"` | Nothing |

## Sessions

When callers are identified, the route runs **stateless**: every request carries its own credentials, nothing is
kept between requests, and any server process can answer any request. Behind a load balancer no sticky sessions are
needed.

## Refusing to start

The route will not start, rather than run open, when:

- `"shared"` and the token variable is unset or shorter than 24 characters;
- `"signed"` and the secret variable is unset or shorter than 32 characters;
- the login named in `[auth] mode` cannot be imported;
- `"none"` and `toolscout mcp --transport http` is asked to listen on an address other than this computer.
