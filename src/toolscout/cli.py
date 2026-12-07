"""Command line: sync, list, allow, block, search, scan, show, review, pending, approve, deny, log, mcp."""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from toolscout import effects, index, registry, runner, state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="toolscout")
    parser.add_argument("--root", default=".", help="project folder (default: current)")
    commands = parser.add_subparsers(dest="command", required=True)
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
        commands.add_parser(name, help=f"{name} one waiting call").add_argument("call_id")
    commands.add_parser("log", help="show recent activity")
    commands.add_parser("mcp", help="start the MCP server")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    try:
        if args.command == "sync":
            report = registry.sync(root, check=args.check)
            stale = report.pop("stale")
            for label, items in report.items():
                for item in items:
                    print(f"{label}: {item}")
            if args.check:
                print("out of date, run sync" if stale else "up to date")
                return 1 if stale or report["problems"] else 0
            print(f"{len(registry.load(root))} tool(s) listed in {registry.MANIFEST}")
        elif args.command == "list":
            for tool_id, entry in registry.load(root).items():
                kinds = ", ".join(entry.get("effects", []))
                print(f"{entry['status']:<9} {'writes' if entry['writes'] else 'reads ':<6} {tool_id}  {kinds}")
        elif args.command in ("allow", "block"):
            for tool_id in args.ids:
                status = "approved" if args.command == "allow" else "blocked"
                registry.set_status(root, tool_id, status)
                print(f"{status}: {tool_id}")
        elif args.command == "search":
            for match in index.search(root, args.query):
                print(f"{match['id']}  {match['description']}")
        elif args.command == "scan":
            found = effects.candidates(root)
            for item in found:
                notes = [] if item["typed"] else ["needs type hints"]
                notes += [] if item["documented"] else ["needs a docstring"]
                print(f"{item['id']}  [{', '.join(item['effects']) or 'none detected'}]  {'; '.join(notes)}")
            print(f"{len(found)} candidate(s). Nothing is exposed until you add @tool, sync and allow.")
        elif args.command == "show":
            module, _, function = args.id.partition(":")
            base = Path(*module.split("."))
            file = f"{base.as_posix()}.py"
            loaded = effects.Project(root).module(file)
            if loaded is None or function not in loaded.functions:
                raise registry.ToolError(f"No function {args.id}")
            print("\n".join(effects.render(effects.Project(root).tree(file, function))))
            print("Detected effects only; absence is not proof of safety.")
        elif args.command == "review":
            from toolscout import review

            review.run(root, args.port, not args.no_browser)
        elif args.command == "pending":
            for call in state.pending(root):
                print(f"{call['id']}  {call['tool_id']}  {call['arguments']}")
        elif args.command == "approve":
            print(runner.approve(root, args.call_id))
        elif args.command == "deny":
            runner.deny(root, args.call_id)
            print(f"denied: {args.call_id}")
        elif args.command == "log":
            for row in state.history(root):
                when = datetime.fromtimestamp(row["at"]).isoformat(sep=" ", timespec="seconds")
                print(f"{when}  {row['event']:<10} {row['tool_id']}  {row['call_id']}")
        else:
            from toolscout.server import build

            build(root).run(show_banner=False)
    except registry.ToolError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
