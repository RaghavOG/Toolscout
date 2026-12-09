# Commands

Form: `python -m toolscout.cli --root <project> <command>`. `--root` goes before the command and
defaults to the current folder.

Two different approvals:
- `allow` approves a **tool** (this function may be offered to agents).
- `approve` approves one **call** (run this write now, with these arguments).

## Setting up

| Command | What it does | Changes |
|---|---|---|
| `init` | Writes `toolscout.toml` with every setting commented out. Never overwrites. | New file |
| `config` | Prints the settings in use and whether each needed key variable is set. Never prints a key. | Nothing |
| `check` | Lists what to fix before production: how callers are identified, missing secrets, limits that are off, dangerous tools, tools that take a person's id without the caller, an out-of-date tool list. Exits with 1 on a problem. | Nothing |
| `scan` | Lists public top-level functions **not** yet marked `@tool`, what each was detected to touch, and whether it needs type hints or a docstring. Reads source only. | Nothing |
| `show module:function` | Prints the call tree of one function with each detected effect and its line. Reads source only. | Nothing |

## Choosing tools

| Command | What it does | Changes |
|---|---|---|
| `sync` | Finds `@tool` functions, works out parameters and effects, compares with the saved list. New and changed tools become `pending`; deleted ones are removed. With embeddings on, also embeds reworded approved tools; with `[examples]` on, writes their example requests. | `toolscout.tools.json`, search cache |
| `sync --check` | Same comparison, writes nothing, exits with 1 if out of date or a file is broken. For CI. | Nothing |
| `list` | Each tool: status (pending, approved, blocked), reads or writes, id, effects, roles, and `DANGEROUS` where it applies. | Nothing |
| `allow ID...` | Approves tools. With embeddings or examples on, prepares their search now. | Tool list, search cache |
| `block ID...` | Blocks tools. A blocked tool stays blocked when its code changes. | Tool list |
| `review [--port N] [--no-browser]` | Runs `sync`, then a local page with call trees and Approve/Block buttons. Stop with Ctrl+C. | Tool list |
| `search "text"` | What an agent would get from `search_tools`: approved tools only. | Search cache |

## Running

| Command | What it does | Changes |
|---|---|---|
| `mcp [--transport stdio\|http]` | Starts the MCP server. With `stdio` your MCP client starts it for you. `http` checks callers as `[auth] mode` says ([access](ACCESS.md)) and refuses to start if that is not set up. | Calls and log |
| `pending` | Write calls waiting for a person, with their arguments and who asked. Expired ones are hidden. | Nothing |
| `approve CALL_ID [--by NAME]` | Runs that call once, if the code is unchanged and the asker's access was not revoked, and prints the result. `--by` records who approved; with `approver_must_differ` it is required and cannot be the asker. | Runs your function |
| `deny CALL_ID [--by NAME]` | Refuses that call. It can never run. | Call database |
| `log` | Last 50 events: requested, approved, started, succeeded, failed, denied, refused (not allowed), with the user (or approver) when known. No arguments or results. | Nothing |

## Users ([details](ACCESS.md))

| Command | What it does | Changes |
|---|---|---|
| `token secret` | Prints a new random signing secret. | Nothing |
| `token create --user NAME [--role R]... [--expires 30d]` | Prints a token for one user. Needs the secret in this terminal. It is not stored. | Nothing |
| `token revoke --user NAME` or `--id ID` | Stops that user's current tokens, or one token, at once. `--user` also stops their calls waiting for approval, with any login mode. | Call database |

## What agents see over MCP

| Tool | Does |
|---|---|
| `search_tools(query, limit)` | Finds approved tools this caller may use, each with its parameters, so the agent can call one straight away |
| `load_tool(tool_id)` | Returns one tool's full description and parameters (optional) |
| `call_tool(tool_id, arguments)` | Runs a read, or queues a write and returns a `call_id` |
| `get_call(call_id)` | Status and result of a queued call |

There is no approve tool over MCP. Over HTTP these requests are [limited](LIMITS.md) and dangerous tools are left
out unless [named](ACCESS.md#dangerous-tools). The server also sends instructions telling the agent to use a tool
rather than explain how the user could do it; replace them with `[server] instructions`.
