"""The tool list file (toolscout.tools.json): what exists and what you approved."""

import json
import os
from pathlib import Path

from toolscout import config
from toolscout.config import ToolError
from toolscout.effects import Project
from toolscout.scanner import code_hash, dependency_hashes, scan

MANIFEST = "toolscout.tools.json"


def load(root: Path) -> dict:
    path = root / MANIFEST
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise ToolError(f"{MANIFEST} is not valid JSON. Restore it from git.") from None


def save(root: Path, tools: dict) -> None:
    text = json.dumps(tools, indent=2, sort_keys=True) + "\n"
    # Replace in one step, so a reader never sees half a file.
    temporary = root / f"{MANIFEST}.{os.getpid()}.tmp"
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, root / MANIFEST)


def sync(root: Path, check: bool = False) -> dict:
    """Compare the code with the tool list. With check=True nothing is written."""
    old = load(root)
    settings = config.load(root)
    found, problems = scan(root, settings["scan"]["exclude"])
    needs_approval = set(settings["approval"]["effects"])
    trusted = set(settings["approval"]["trusted"])
    dangerous_effects = set(settings["approval"]["dangerous"])
    project = Project(root)
    for tool_id, entry in found.items():
        entry["effects"] = project.kinds(entry["file"], entry["function"])
        # Detected changes need approval even without writes=True, unless you list the tool as
        # trusted. A writes=True label always counts.
        detected = tool_id not in trusted and bool(needs_approval & set(entry["effects"]))
        # A dangerous tool always waits for a person, even one listed as trusted.
        risky = bool(entry.get("dangerous")) or bool(dangerous_effects & set(entry["effects"]))
        entry["writes"] = entry["writes"] or detected or risky
    report = {"new": [], "changed": [], "described": [], "removed": [], "disabled": [],
              "problems": [f"{where}: {why}" for where, why in problems.items()]}
    tools = {}
    for tool_id, entry in found.items():
        before = old.get(tool_id)
        if before is None:
            report["new"].append(tool_id)
            tools[tool_id] = {**entry, "status": "pending"}
            continue
        different = {key for key, value in entry.items() if before.get(key) != value}
        status = before["status"]
        if different - {"description"}:
            report["changed"].append(tool_id)
            # A blocked tool stays blocked when its code changes.
            status = "blocked" if status == "blocked" else "pending"
        elif different:
            report["described"].append(tool_id)
        tools[tool_id] = {**entry, "status": status}
    for tool_id in sorted(set(old) - set(found)):
        before = old[tool_id]
        # A broken file is not a deleted one: keep the entry, but switch it off.
        broken = tool_id in problems or before["file"] in problems or (
            set(before.get("dependencies", {})) & set(problems))
        if broken:
            report["disabled"].append(tool_id)
            status = "blocked" if before["status"] == "blocked" else "pending"
            tools[tool_id] = {**before, "status": status}
        else:
            report["removed"].append(tool_id)
    if not check:
        save(root, tools)
    report["stale"] = tools != old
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
    try:
        # Imports are followed again, so a new file that takes a library's place counts as a change.
        same = code_hash(path.read_bytes()) == entry["hash"] \
            and dependency_hashes(root, path) == entry.get("dependencies", {})
    except (OSError, SyntaxError, ValueError):
        same = False
    if not same:
        raise ToolError(f"Tool code changed since approval, run sync: {tool_id}")
    return entry


def may_use(entry: dict, caller) -> bool:
    """Whether this caller (None if nobody is identified) may see and call a tool."""
    roles = entry.get("roles", [])
    if not roles and not entry.get("caller"):
        return True
    if caller is None:  # a tool that asks who is calling is closed when nobody can say
        return False
    return not roles or bool(set(roles) & set(caller.roles))


def dangerous(root: Path, entry: dict) -> bool:
    """Marked @tool(dangerous=True), or does something listed in [approval] dangerous."""
    return bool(entry.get("dangerous")) or bool(
        set(entry.get("effects", [])) & set(config.load(root)["approval"]["dangerous"]))


def reachable(root: Path, tool_id: str, entry: dict, remote: bool) -> bool:
    """Dangerous tools are not offered over HTTP unless [approval] remote_dangerous names them."""
    return not remote or tool_id in config.load(root)["approval"]["remote_dangerous"] or not dangerous(root, entry)


def usable(root: Path, tool_id: str, caller, remote: bool = False) -> dict:
    """approved(), for one caller. A tool they may not use looks the same as one that does not exist."""
    entry = load(root).get(tool_id)
    if entry is not None and not (may_use(entry, caller) and reachable(root, tool_id, entry, remote)):
        raise ToolError(f"Tool not available: {tool_id}")
    return approved(root, tool_id)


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
