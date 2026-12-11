# Guides

Task-focused pages. Each one stands alone.

## Tools

- [Writing tools](writing-tools.md): signatures, types, docstrings, async, errors, what to avoid.
- [Better search](search-tuning.md): embeddings, example requests, descriptions that are found.

## Access

- [Who may connect](authentication.md): pick a login mode.
- [Your own login](own-login.md): sessions, API keys, gateways, OAuth / OpenID Connect.
- [Signed tokens](signed-tokens.md): built-in per-user tokens and revocation.
- [Roles and record ownership](roles.md): what each caller may do.

## Safety

- [Dangerous tools](dangerous-tools.md): deletes, processes, `eval`, kept off HTTP.
- [Approving calls](approving-calls.md): pending writes, who may approve.
- [Limits](limits.md): rate, size, concurrency, per caller.
- [Middleware](middleware.md): your own checks on every request.

## Running it

- [Your own models and databases](custom-backends.md): Ollama, local embeddings, vector databases, Postgres, Redis.
- [Going to production](production.md): the checklist.
- [Troubleshooting](troubleshooting.md): common errors and what they mean.
