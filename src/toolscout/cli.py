"""Command line: sync, list, allow, block, search, mcp."""

import argparse
import sys
from pathlib import Path

from toolscout import registry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="toolscout")
    parser.add_argument("--root", default=".", help="project folder (default: current)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="find @tool functions")
    commands.add_parser("list", help="show tools and their status")
    for name in ("allow", "block"):
        commands.add_parser(name, help=f"{name} tools").add_argument("ids", nargs="+")
    commands.add_parser("search", help="search approved tools").add_argument("query")
    commands.add_parser("mcp", help="start the MCP server")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    try:
        if args.command == "sync":
            for label, items in registry.sync(root).items():
                for item in items:
                    print(f"{label}: {item}")
            print(f"{len(registry.load(root))} tool(s) listed in {registry.MANIFEST}")
        elif args.command == "list":
            for tool_id, entry in registry.load(root).items():
                print(f"{entry['status']:<9} {'writes' if entry['writes'] else 'reads ':<6} {tool_id}")
        elif args.command in ("allow", "block"):
            for tool_id in args.ids:
                status = "approved" if args.command == "allow" else "blocked"
                registry.set_status(root, tool_id, status)
                print(f"{status}: {tool_id}")
        elif args.command == "search":
            for match in registry.search(root, args.query):
                print(f"{match['id']}  {match['description']}")
        else:
            from toolscout.server import build

            build(root).run(show_banner=False)
    except registry.ToolError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
