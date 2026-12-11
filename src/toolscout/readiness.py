"""`toolscout check`: what to fix or know before other people use this server.

Each finding is (level, message). "problem" means the server would refuse to start, or would be open in a way
you probably did not mean. "warning" is worth a decision. "note" is for information.
"""

import os
from pathlib import Path

from toolscout import config, registry
from toolscout.config import ToolError
from toolscout.review import PERSON_IDS
from toolscout.web import LOCAL_HOSTS, MIN_TOKEN_LENGTH


def check(root: Path) -> list[tuple[str, str]]:
    try:
        settings = config.load(root)
    except ToolError as error:
        return [("problem", str(error))]
    found: list[tuple[str, str]] = []
    found += _access(root, settings)
    found += _limits(settings["limits"])
    found += _tools(root, settings)
    if settings["server"]["host"] not in LOCAL_HOSTS:
        found.append(("warning", f"server.host is {settings['server']['host']}: put an HTTPS proxy in front, "
                                 "since tokens travel in every request."))
    if settings["embeddings"]["provider"] == "none" and settings["search"]["provider"] == "builtin":
        found.append(("note", "Search uses keywords only. Vaguely worded requests find the right tool far less "
                              "often; see docs/guides/search-tuning.md."))
    return found


def _access(root: Path, settings: dict) -> list[tuple[str, str]]:
    mode, found = settings["auth"]["mode"], []
    if mode == "none":
        level = "problem" if settings["server"]["host"] not in LOCAL_HOSTS else "warning"
        found.append((level, '[auth] mode = "none": anyone who can reach the server can use every tool it offers.'))
    elif mode == "shared":
        if len(os.environ.get(settings["server"]["token_env"], "")) < MIN_TOKEN_LENGTH:
            found.append(("problem", f"{settings['server']['token_env']} is not set to at least {MIN_TOKEN_LENGTH} "
                                     "characters in this terminal; the HTTP server will not start. (If you pass "
                                     "authenticate= to mount(), name it in [auth] mode instead, so this check sees it.)"))
        found.append(("warning", "One shared token: callers cannot be told apart, so roles, per-user limits and "
                                 "who-asked records are not available. Use signed tokens or your own login."))
    elif mode == "signed":
        if len(os.environ.get(settings["auth"]["secret_env"], "")) < 32:
            found.append(("problem", f"{settings['auth']['secret_env']} is not set to at least 32 characters in "
                                     "this terminal; the HTTP server will not start."))
    else:
        try:
            config.plugin(root, mode)
        except ToolError as error:
            found.append(("problem", str(error)))
    if mode != "shared" and not settings["approval"]["approver_must_differ"]:
        found.append(("warning", "[approval] approver_must_differ is off: someone could approve their own call."))
    return found


def _limits(limits: dict) -> list[tuple[str, str]]:
    found = []
    off = [name for name in ("calls_per_minute", "calls_per_day", "concurrent_calls", "max_request_kb")
           if not limits[name]]
    if off:
        found.append(("warning", f"These limits are off: {', '.join(off)}."))
    if limits["backend"] == "memory":
        found.append(("note", "Limits are counted in this process only: they restart with it, and several "
                              "server processes each count separately."))
    return found


def _tools(root: Path, settings: dict) -> list[tuple[str, str]]:
    found = []
    try:
        report = registry.sync(root, check=True)
    except ToolError as error:
        return [("problem", str(error))]
    if report["stale"]:
        found.append(("warning", "toolscout.tools.json is out of date with the code: run toolscout sync."))
    for problem in report["problems"]:
        found.append(("warning", f"not a tool: {problem}"))
    tools = registry.load(root)
    approved = {i: t for i, t in tools.items() if t["status"] == "approved"}
    pending = [i for i, t in tools.items() if t["status"] == "pending"]
    if pending:
        found.append(("note", f"{len(pending)} tool(s) wait for your review: toolscout review"))
    remote = set(settings["approval"]["remote_dangerous"])
    for tool_id, entry in sorted(approved.items()):
        if registry.dangerous(root, entry):
            where = "offered over HTTP" if tool_id in remote else "local connections only"
            found.append(("note", f"dangerous tool {tool_id} ({where}); every call waits for a person."))
        named = sorted(PERSON_IDS & set(entry["parameters"]["properties"]))
        if named and not entry.get("caller"):
            found.append(("warning", f"{tool_id} takes {', '.join(named)} but not the caller, so anyone can pass "
                                     "anyone's. Add a Caller parameter and check it."))
    for tool_id in sorted(remote - set(tools)):
        found.append(("warning", f"[approval] remote_dangerous names {tool_id}, which does not exist."))
    return found
