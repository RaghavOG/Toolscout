"""The tool list file (toolscout.tools.json): what exists and what you approved."""

import json
import re
from pathlib import Path

from toolscout.scanner import file_hash, scan

MANIFEST = "toolscout.tools.json"


class ToolError(Exception):
    """A message that is safe to show to the agent."""


def load(root: Path) -> dict:
    path = root / MANIFEST
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(root: Path, tools: dict) -> None:
    text = json.dumps(tools, indent=2, sort_keys=True) + "\n"
    (root / MANIFEST).write_text(text, encoding="utf-8")


def sync(root: Path) -> dict:
    """Compare the code with the tool list. New or changed tools need approval."""
    old = load(root)
    found, problems = scan(root)
    report = {"new": [], "changed": [], "removed": [], "problems": problems}
    tools = {}
    for tool_id, entry in found.items():
        before = old.get(tool_id)
        if before and all(before.get(key) == value for key, value in entry.items()):
            tools[tool_id] = before
            continue
        report["changed" if before else "new"].append(tool_id)
        # A blocked tool stays blocked when its code changes.
        status = "blocked" if before and before["status"] == "blocked" else "pending"
        tools[tool_id] = {**entry, "status": status}
    report["removed"] = sorted(set(old) - set(found))
    save(root, tools)
    return report


def set_status(root: Path, tool_id: str, status: str) -> None:
    tools = load(root)
    if tool_id not in tools:
        raise ToolError(f"Unknown tool: {tool_id}")
    tools[tool_id]["status"] = status
    save(root, tools)


def approved(root: Path, tool_id: str) -> dict:
    """Return an approved tool whose code still matches what was approved."""
    entry = load(root).get(tool_id)
    if entry is None or entry["status"] != "approved":
        raise ToolError(f"Tool not available: {tool_id}")
    path = root / entry["file"]
    if not path.is_file() or file_hash(path.read_bytes()) != entry["hash"]:
        raise ToolError(f"Tool code changed since approval, run sync: {tool_id}")
    return entry


def search(root: Path, query: str, limit: int = 5) -> list[dict]:
    """Simple word matching. Week 2 replaces this with keyword + vector search."""
    wanted = _words(query)
    scored = []
    for tool_id, entry in load(root).items():
        if entry["status"] != "approved":
            continue
        score = len(wanted & _words(f"{tool_id} {entry['description']}"))
        if score:
            scored.append((-score, tool_id, entry["description"].split("\n")[0]))
    return [{"id": i, "description": d} for _, i, d in sorted(scored)[: max(1, min(limit, 20))]]


def _words(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    # Drop a plural "s" so "orders" matches "order".
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words}


def check_arguments(schema: dict, arguments: dict) -> None:
    checks = {
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "array": lambda v: isinstance(v, list),
        "object": lambda v: isinstance(v, dict),
        "null": lambda v: v is None,
    }
    unknown = set(arguments) - set(schema["properties"])
    missing = set(schema["required"]) - set(arguments)
    if unknown or missing:
        raise ToolError(f"Bad arguments. Unknown: {sorted(unknown)}. Missing: {sorted(missing)}.")
    for name, value in arguments.items():
        kinds = schema["properties"][name]["type"]
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not any(checks[kind](value) for kind in kinds):
            raise ToolError(f"Bad type for '{name}', expected {' or '.join(kinds)}.")
