"""Command line: init, config, sync, list, allow, block, search, scan, show, review, pending, approve, deny, log,
check, connect, token, mcp."""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

from toolscout import auth, config, effects, index, registry, runner, state

SAMPLE_FILE = "sample_tools.py"
SAMPLE = '''"""Two tools to try ToolScout with. Replace them with your own functions."""

import json
from pathlib import Path

from toolscout import tool

NOTES = Path(__file__).with_name("notes.json")


def read() -> list[str]:
    return json.loads(NOTES.read_text(encoding="utf-8")) if NOTES.exists() else []


@tool
def find_notes(word: str) -> list:
    """Find saved notes that contain a word."""
    return [note for note in read() if word.lower() in note.lower()]


@tool
def add_note(text: str) -> dict:
    """Save a new note."""
    notes = [*read(), text]
    NOTES.write_text(json.dumps(notes, ensure_ascii=False), encoding="utf-8")
    return {"saved": text, "total": len(notes)}
'''


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a Windows console may not know every character
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="toolscout")
    parser.add_argument("--version", action="version", version=f"toolscout {version('toolscout')}")
    parser.add_argument("--root", default=".", help="project folder (default: current)")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("init", help="write a commented toolscout.toml")
    start.add_argument("--sample", action="store_true", help=f"also write {SAMPLE_FILE}, two tools to try")
    commands.add_parser("config", help="show the settings in use")
    sync = commands.add_parser("sync", help="find @tool functions")
    sync.add_argument("--check", action="store_true", help="write nothing, fail if the list is out of date")
    commands.add_parser("list", help="show tools and their status")
    for name in ("allow", "block"):
        commands.add_parser(name, help=f"{name} tools").add_argument("ids", nargs="+")
    commands.add_parser("search", help="search approved tools").add_argument("query")
    commands.add_parser("scan", help="list unmarked functions that could become tools")
    commands.add_parser("show", help="call tree and detected effects").add_argument("id", help="module:function")
    page = commands.add_parser("review", help="approve or block tools in your browser")
    page.add_argument("--port", type=int, default=0)
    page.add_argument("--no-browser", action="store_true")
    commands.add_parser("pending", help="show write calls waiting for approval")
    for name in ("approve", "deny"):
        decision = commands.add_parser(name, help=f"{name} one waiting call")
        decision.add_argument("call_id")
        decision.add_argument("--by", default="", help="who is deciding (needed to approve when approver_must_differ is on)")
    commands.add_parser("check", help="list what to fix before going to production")
    commands.add_parser("log", help="show recent activity")
    old = commands.add_parser("purge", help="delete old calls, their arguments and results, and old log entries")
    old.add_argument("--days", type=int, required=True, help="keep this many days")
    link = commands.add_parser("connect", help="print the settings that connect an agent on this computer")
    link.add_argument("--name", default="", help="what the agent calls this server (default: server.name)")
    token = commands.add_parser("token", help="signed tokens for individual users").add_subparsers(
        dest="action", required=True)
    token.add_parser("secret", help="print a new random signing secret")
    create = token.add_parser("create", help="print a token for one user")
    create.add_argument("--user", required=True)
    create.add_argument("--role", action="append", default=[], help="repeat for more than one")
    create.add_argument("--expires", default="30d", help="such as 15m, 12h or 30d (default)")
    withdraw = token.add_parser("revoke", help="stop a token working").add_mutually_exclusive_group(required=True)
    withdraw.add_argument("--id", help="one token")
    withdraw.add_argument("--user", help="every token this user holds now")
    mcp = commands.add_parser("mcp", help="start the MCP server")
    mcp.add_argument("--transport", choices=["stdio", "http"], help="overrides server.transport")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    try:
        if args.command == "init":
            files = {root / config.FILE: config.template(), **({root / SAMPLE_FILE: SAMPLE} if args.sample else {})}
            for path in files:
                if path.exists():
                    raise registry.ToolError(f"{path} already exists, nothing changed.")
            for path, text in files.items():
                path.write_text(text, encoding="utf-8")
                print(f"Wrote {path}")
            print("Next: " + ("" if args.sample else "mark a function with @tool, then ") + "toolscout sync, toolscout review")
        elif args.command == "config":
            _show_config(root)
        elif args.command == "sync":
            report = registry.sync(root, check=args.check)
            stale = report.pop("stale")
            for label, items in report.items():
                for item in items:
                    print(f"{label}: {item}")
            if args.check:
                print("out of date, run sync" if stale else "up to date")
                return 1 if stale or report["problems"] else 0
            print(f"{len(registry.load(root))} tool(s) listed in {registry.MANIFEST}")
            _prepare(root)
        elif args.command == "list":
            for tool_id, entry in registry.load(root).items():
                kinds = ", ".join(entry.get("effects", []))
                access = f"  roles: {', '.join(entry['roles'])}" if entry.get("roles") else ""
                access += "  DANGEROUS" if registry.dangerous(root, entry) else ""
                access += "  receives caller" if entry.get("caller") else ""
                print(f"{entry['status']:<9} {'writes' if entry['writes'] else 'reads ':<6} {tool_id}  {kinds}{access}")
        elif args.command in ("allow", "block"):
            for tool_id in args.ids:
                status = "approved" if args.command == "allow" else "blocked"
                registry.set_status(root, tool_id, status)
                print(f"{status}: {tool_id}")
            if args.command == "allow":
                _prepare(root)
        elif args.command == "search":
            for match in index.search(root, args.query):
                print(f"{match['id']}  {match['description']}")
        elif args.command == "scan":
            found = effects.candidates(root, config.load(root)["scan"]["exclude"])
            for item in found:
                notes = [] if item["typed"] else ["needs type hints"]
                notes += [] if item["documented"] else ["needs a docstring"]
                print(f"{item['id']}  [{', '.join(item['effects']) or 'none detected'}]  {'; '.join(notes)}")
            print(f"{len(found)} candidate(s). Nothing is exposed until you add @tool, sync and allow.")
        elif args.command == "show":
            module, _, function = args.id.partition(":")
            base = Path(*module.split("."))
            file = f"{base.as_posix()}.py"
            project = effects.Project(root)
            loaded = project.module(file)
            if loaded is None or function not in loaded.functions:
                raise registry.ToolError(f"No function {args.id}")
            print("\n".join(effects.render(project.tree(file, function))))
            for line in project.startup(file):
                print(f"Before every call, outside functions: {line}")
            print("Detected effects only; absence is not proof of safety.")
        elif args.command == "review":
            from toolscout import review

            review.run(root, args.port, not args.no_browser)
        elif args.command == "pending":
            for call in state.pending(root):
                asked_by = state.owner(call)
                by = f"  asked by {asked_by['user_id']}" if asked_by else ""
                print(f"{call['id']}  {call['tool_id']}  {call['arguments']}{by}")
        elif args.command == "approve":
            print(runner.approve(root, args.call_id, args.by))
        elif args.command == "deny":
            runner.deny(root, args.call_id, args.by)
            print(f"denied: {args.call_id}")
        elif args.command == "log":
            for row in state.history(root):
                when = datetime.fromtimestamp(row["at"]).isoformat(sep=" ", timespec="seconds")
                line = f"{when}  {row['event']:<10} {row['tool_id']}  {row['call_id']}  {row.get('user') or ''}"
                print(line.rstrip())
        elif args.command == "purge":
            calls, events = state.purge(root, args.days)
            print(f"deleted {calls} call(s) and {events} log entries older than {args.days} day(s)")
        elif args.command == "check":
            from toolscout import readiness

            found = readiness.check(root)
            for level, message in found:
                print(f"{level:<7} {message}")
            print("no problems found" if not found else f"{len(found)} item(s)")
            return 1 if any(level == "problem" for level, _ in found) else 0
        elif args.command == "connect":
            _connect(root, args.name or config.load(root)["server"]["name"])
        elif args.command == "token":
            _token(root, args)
        else:
            server_settings = config.load(root)["server"]
            index.use_one_thread(root)  # this process is ToolScout's own
            if (args.transport or server_settings["transport"]) == "http":
                from toolscout.web import serve

                serve(root)
            else:
                from toolscout.server import build

                build(root).run(show_banner=False)
    except registry.ToolError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _connect(root: Path, name: str) -> None:
    """Full paths, because an agent does not start in your project or your virtual environment."""
    command = [sys.executable, "-m", "toolscout.cli", "--root", str(root), "mcp", "--transport", "stdio"]
    print("Claude Code:\n")
    print(f"  {subprocess.list2cmdline(['claude', 'mcp', 'add', name, '--', *command])}")
    print("\nClaude Desktop, Cursor and other clients with an mcpServers setting:\n")
    print(json.dumps({"mcpServers": {name: {"command": command[0], "args": command[1:]}}}, indent=2, ensure_ascii=False))
    approved = sum(entry["status"] == "approved" for entry in registry.load(root).values())
    print(f"\n{approved} approved tool(s) would be offered." + ("" if approved else " Run toolscout review first."))


def _token(root: Path, args) -> None:
    if args.action == "secret":
        print(auth.new_secret())
    elif args.action == "create":
        token, token_id = auth.issue(root, args.user, args.role, auth.seconds(args.expires))
        # Only the token goes to standard output, so it can be captured on its own.
        print(token)
        print(f"user {args.user}, roles {', '.join(args.role) or 'none'}, lasts {args.expires}, id {token_id}. "
              "It is not stored: copy it now.", file=sys.stderr)
        if config.load(root)["auth"]["mode"] != "signed":
            print('note: the server ignores it until [auth] mode = "signed" is set', file=sys.stderr)
    else:
        if not (args.id or args.user):  # an unset shell variable would otherwise "revoke" nobody
            raise config.ToolError("--id and --user must not be empty")
        auth.revoke(root, token_id=args.id or "", user=args.user or "")
        print(f"revoked: {'token ' + args.id if args.id else 'all current tokens of ' + args.user}")


def _prepare(root: Path) -> None:
    """Embed new tools now. A failure is reported but does not undo the command."""
    try:
        embedded = index.prepare(root)
    except Exception as error:
        print(f"search not prepared, the first search will try again: {error}", file=sys.stderr)
        return
    if embedded:
        print(f"embedded {embedded} tool(s) for search")


def _show_config(root: Path) -> None:
    """Settings in use. Says whether a key variable is set, never its value."""
    settings = config.load(root)
    print(f"file: {root / config.FILE}{'' if (root / config.FILE).exists() else ' (not present, all defaults)'}")
    for section, values in settings.items():
        print(f"\n[{section}]")
        for key, value in values.items():
            print(f"{key} = {value!r}")
    if settings["auth"]["mode"] == "signed":
        name = settings["auth"]["secret_env"]
        print(f"\nauth: {name} is {'set' if os.environ.get(name) else 'NOT set'} in this terminal")
    env_file = root / ".env"
    local = config.read_env_file(env_file) if env_file.is_file() else {}
    print()
    for section in ("embeddings", "rerank", "examples"):
        name = config.key_variable(settings[section])
        if settings[section]["provider"] == "openai" and name:
            print(f"{section}: {name} is {'set' if os.environ.get(name) or local.get(name) else 'NOT set'}")


if __name__ == "__main__":
    sys.exit(main())
