"""Check a call, then hand it to the worker process. Writes wait for a person."""

import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from toolscout import auth, config, registry, state
from toolscout.registry import ToolError
from toolscout.sdk import Caller

log = logging.getLogger(__name__)

# Never handed to tool code, whatever the settings say.
PRIVATE_VARIABLES = {"TOOLSCOUT_TOKEN", "TOOLSCOUT_SECRET"}


def call(root: Path, tool_id: str, arguments: dict, who: auth.Identity | None = None, remote: bool = False) -> dict:
    """Run a read now, or queue a write for approval. remote: the request came over HTTP."""
    caller = who.caller if who else None
    user = caller.user_id if caller else ""
    try:
        entry = registry.usable(root, tool_id, caller, remote)
    except ToolError:
        listed = registry.load(root).get(tool_id)
        if listed is not None and not (registry.may_use(listed, caller)
                                       and registry.reachable(root, tool_id, listed, remote)):
            state.audit(root, "refused", tool_id, user=user)
        raise
    registry.check_arguments(entry["parameters"], arguments)
    if entry["writes"]:
        asked_by = {"user_id": user, "roles": list(caller.roles), "token_id": who.token_id,
                    "issued": who.issued} if who else None
        call_id = state.create(root, tool_id, arguments, _fingerprint(entry), asked_by)
        return {"status": "pending_approval", "call_id": call_id,
                "message": f"A person must run: toolscout approve {call_id}"}
    return {"status": "done", "result": _execute(root, tool_id, entry, arguments, caller=caller)}


def approve(root: Path, call_id: str, by: str = ""):
    """Run one pending write. Only the command line calls this, never MCP.

    by: who is approving. With [approval] approver_must_differ it is required, and it cannot be the
    person who asked for the call.
    """
    waiting = state.get(root, call_id)
    if waiting is None:
        raise ToolError(f"No pending call: {call_id} (unknown, expired or already handled)")
    asked_by = state.owner(waiting)
    if config.load(root)["approval"]["approver_must_differ"]:
        if not by.strip():
            raise ToolError("Say who is approving: toolscout approve <call_id> --by <your name>")
        if asked_by and by.strip() == asked_by["user_id"]:
            raise ToolError("The person who asked for a call cannot approve it.")
    if not state.claim(root, call_id, "running"):
        raise ToolError(f"No pending call: {call_id} (unknown, expired or already handled)")
    tool_id = waiting["tool_id"]
    try:
        state.audit(root, "approved", tool_id, call_id, by.strip())
        caller = Caller(asked_by["user_id"], tuple(asked_by["roles"])) if asked_by else None
        if asked_by and auth.is_revoked(root, asked_by["token_id"], asked_by["user_id"], asked_by["issued"]):
            raise ToolError("The access of whoever asked for this was revoked.")
        entry = registry.usable(root, tool_id, caller)
        if _fingerprint(entry) != waiting["code"]:
            raise ToolError("The code changed after this call was requested.")
        result = _execute(root, tool_id, entry, json.loads(waiting["arguments"]), call_id, caller)
    except ToolError as error:
        _finish(root, call_id, "failed", str(error))
        raise
    except BaseException:  # Ctrl+C or a fault here must not leave the call "running" for ever
        _finish(root, call_id, "failed", state.STOPPED)
        raise
    _finish(root, call_id, "done", result)
    return result


def _finish(root: Path, call_id: str, status: str, answer) -> None:
    """The tool has already run, so a busy database gets more than one chance to store how it ended."""
    for attempts_left in (2, 1, 0):
        try:
            return state.finish(root, call_id, status, answer)
        except Exception:
            if not attempts_left:
                raise
            time.sleep(0.2)


def deny(root: Path, call_id: str, by: str = "") -> None:
    waiting = state.get(root, call_id)
    if waiting is None or not state.claim(root, call_id, "denied"):
        raise ToolError(f"No pending call: {call_id}")
    state.audit(root, "denied", waiting["tool_id"], call_id, by.strip() or (state.owner(waiting) or {}).get("user_id", ""))


def status(root: Path, call_id: str, who: auth.Identity | None = None) -> dict:
    """Only whoever asked for a call can read it. To anyone else it does not exist."""
    found = state.get(root, call_id)
    asked_by = state.owner(found) if found else None
    if found is None or (asked_by["user_id"] if asked_by else None) != (who.caller.user_id if who else None):
        raise ToolError(f"Unknown call: {call_id}")
    answer = json.loads(found["answer"]) if found["answer"] else None
    return {"status": found["status"], "result": answer}


def _fingerprint(entry: dict) -> str:
    return json.dumps([entry["hash"], entry.get("dependencies", {})], sort_keys=True)


def _execute(root: Path, tool_id: str, entry: dict, arguments: dict, call_id: str = "", caller: Caller | None = None):
    request = {"root": str(root), "file": entry["file"], "function": entry["function"],
               "hash": entry["hash"], "dependencies": list(entry.get("dependencies", {})), "arguments": arguments}
    user = caller.user_id if caller else ""
    if parameter := entry.get("caller"):
        if caller is None:
            raise ToolError(f"Tool not available: {tool_id}")
        request["caller"] = {"parameter": parameter, "user_id": caller.user_id, "roles": list(caller.roles)}
    settings = config.load(root)
    limits = settings["run"]
    interpreter = str(root / limits["python"]) if limits["python"] else sys.executable
    environment = _environment(root, settings)
    state.audit(root, "started", tool_id, call_id, user)
    try:
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "result.json"
            try:
                subprocess.run(
                    # -P: the project folder must not take the place of modules the worker itself needs.
                    [interpreter, "-P", "-m", "toolscout.worker", str(output)],
                    input=json.dumps(request), text=True, cwd=root, timeout=limits["timeout"],
                    env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except subprocess.TimeoutExpired:
                raise ToolError(f"Tool took longer than {limits['timeout']} seconds.") from None
            except OSError as error:
                raise ToolError(f"Cannot start the Python set in run.python: {error}") from None
            if not output.exists():
                raise ToolError("Tool process ended without a result.")
            # One character is at most 12 bytes (an emoji is written \ud83d\ude00), so a huge result is
            # refused without reading it.
            if output.stat().st_size > 12 * limits["max_result_chars"] + 1000:
                raise ToolError("Tool result is too large.")
            try:
                answer = json.loads(output.read_text(encoding="utf-8"))
                answer["ok"], answer.get("result")
            except (ValueError, LookupError, TypeError, AttributeError):  # it stopped while writing
                raise ToolError("Tool process ended without a result.") from None
        if not answer["ok"]:
            # Where it went wrong is for whoever runs the server, not for the agent.
            log.warning("%s failed\n%s", tool_id, answer.get("trace", ""))
            raise ToolError(f"Tool failed: {answer['error']}")
        if len(json.dumps(answer["result"], ensure_ascii=False)) > limits["max_result_chars"]:
            raise ToolError("Tool result is too large.")
    except ToolError:
        state.audit(root, "failed", tool_id, call_id, user)
        raise
    try:
        state.audit(root, "succeeded", tool_id, call_id, user)
    except Exception:  # the work is done: saying it failed would invite someone to do it twice
        log.exception("%s succeeded, but the audit log could not be written", tool_id)
    return answer["result"]


def _environment(root: Path, settings: dict) -> dict:
    """What tool code sees: your environment, plus run.env_file, minus the hidden names."""
    extra = {}
    if name := settings["run"]["env_file"]:
        try:
            extra = config.read_env_file(root / name)
        except OSError:
            raise ToolError(f"Cannot read run.env_file: {name}") from None
    # Windows ignores case in these names, so "my_secret" and "MY_SECRET" are one variable there.
    fold = str.upper if os.name == "nt" else str
    hidden = PRIVATE_VARIABLES | {settings["server"]["token_env"], settings["auth"]["secret_env"]}
    hidden = {fold(name) for name in hidden | set(settings["run"]["hide_env"])}
    # Variables already set in your environment win over the file.
    return {k: v for k, v in {**extra, **os.environ}.items() if fold(k) not in hidden}
