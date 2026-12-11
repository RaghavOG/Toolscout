# Signed tokens

For when you have no login of your own but need to tell users apart.

```toml
[auth]
mode = "signed"
secret_env = "TOOLSCOUT_SECRET"   # the variable holding the signing secret
```

Make a secret once. This keeps it off the screen:

```powershell
$env:TOOLSCOUT_SECRET = toolscout token secret
```

That lasts for this terminal only. For a real server, keep the secret wherever you keep passwords and set the
variable when the server starts. **Anyone with the secret can make a token for any user and role.** Changing it
cancels every token. Use a different secret for each project.

Give someone a token:

```powershell
toolscout token create --user asha --role member --expires 30d
```

The token is printed once and not stored. Repeat `--role` for several roles; `--expires` takes `15m`, `12h`, `30d`
(at most 366 days). It is a standard JWT signed with HS256: whoever holds it can **read** the user, roles and expiry
inside, but cannot change them. The algorithm is fixed by the server, never taken from the token.

If you want your own token format instead (a different algorithm, claims or issuer), use your own login above.

## Take access back

```powershell
toolscout token revoke --user asha
```

- With signed tokens, `--user` cancels every token the user holds now (later ones work) and `--id` cancels one.
- With any mode that identifies people, `--user` also stops that user's calls **already waiting for approval**.
- With your own login, stop new requests in your own login system; ToolScout asks your function every time.

Revocations are kept with the call database (`.toolscout/state.db`, or your own store). Several servers need one
shared store.

## What is inside a token

```json
{"sub": "asha", "roles": ["member"], "jti": "9c1d...", "aud": "toolscout", "iat": 1765400000, "exp": 1767992000}
```

`aud` must match, so tokens made for another service are refused. `jti` is the token's id (used by `token revoke --id`), `iat` when it was made (used by `token revoke --user`).

Next: [roles and record ownership](roles.md).
