# Files ToolScout writes

| Path | Written by | Commit it | Holds |
|---|---|---|---|
| `toolscout.toml` | You, `toolscout init` | **Yes** | Settings |
| `toolscout.tools.json` | `sync`, `allow`, `block`, review page | **Yes** | Every tool: file, function, description, parameter schema, effects, writes, roles, dangerous, examples, hashes, status |
| `.toolscout/state.db` | The server, `approve`, `deny`, `token revoke` | No | Pending calls with arguments and results, the audit log, revocations |
| `.toolscout/index.db` | Search | No | Tool and example vectors (the keyword index is kept in memory) |
| `.toolscout/examples.json` | `sync`, `allow`, server start | No | Example requests written by a model, keyed by a hash of what they were written from |
| `.env` | You | **Never** | Model API keys |

The folder is `[storage] directory` (default `.toolscout`). Everything in it except `state.db` can be deleted at any
time and is rebuilt; deleting `state.db` loses pending calls, history and revocations.

## `toolscout.tools.json`

```json
{
  "tools.shop:refund_order": {
    "file": "tools/shop.py",
    "function": "refund_order",
    "description": "Refund a paid order. The money goes back to the card it was paid with.",
    "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}},
                   "required": ["order_id"], "additionalProperties": false},
    "caller": "caller",
    "roles": ["support"],
    "effects": ["database-read", "database-write"],
    "writes": true,
    "hash": "5f1c...",
    "dependencies": {"db.py": "a93e..."},
    "status": "approved"
  }
}
```

It is replaced in one step on every write, so a reader never sees half a file. Review changes to it like code: a
changed `status` is an approval.

## Security of stored data

`state.db` holds call arguments and results unencrypted. Restrict access to the folder, and back it up if you rely
on the audit log or revocations. With several servers, use one shared
[store](../guides/custom-backends.md#your-own-database-for-calls-and-the-audit-log).
