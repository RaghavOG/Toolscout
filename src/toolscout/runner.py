"""Check a call, then hand it to the worker process. Writes wait for a person."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from toolscout import config, registry, state
from toolscout.registry import ToolError

# Never handed to tool code, whatever the settings say.
PRIVATE_VARIABLES = {"TOOLSCOUT_TOKEN"}


def call(root: Path, tool_id: str, arguments: dict) -> dict:
    """Run a read now, or queue a write for approval."""
    entry = registry.approved(root, tool_id)
    registry.check_arguments(entry["parameters"], arguments)
    if entry["writes"]:
        call_id = state.create(root, tool_id, arguments, _fingerprint(entry))
        return {"status": "pending_approval", "call_id": call_id,
                "message": f"A person must run: toolscout approve {call_id}"}
    return {"status": "done", "result": _execute(root, tool_id, entry, arguments)}


def approve(root: Path, call_id: str):
    """Run one pending write. Only the command line calls this, never MCP."""
    waiting = state.get(root, call_id)
    if waiting is None or not state.claim(root, call_id, "running"):
        raise ToolError(f"No pending call: {call_id} (unknown, expired or already handled)")
    tool_id = waiting["tool_id"]
    try:
        entry = registry.approved(root, tool_id)
        if _fingerprint(entry) != waiting["code"]:
            raise ToolError("The code changed after this call was requested.")
        result = _execute(root, tool_id, entry, json.loads(waiting["arguments"]), call_id)
    except ToolError as error:
        state.finish(root, call_id, "failed", str(error))
        raise
    state.finish(root, call_id, "done", result)
    return result


def deny(root: Path, call_id: str) -> None:
    waiting = state.get(root, call_id)
    if waiting is None or not state.claim(root, call_id, "denied"):
        raise ToolError(f"No pending call: {call_id}")
    state.audit(root, "denied", waiting["tool_id"], call_id)


def status(root: Path, call_id: str) -> dict:
    found = state.get(root, call_id)
    if found is None:
        raise ToolError(f"Unknown call: {call_id}")
    answer = json.loads(found["answer"]) if found["answer"] else None
    return {"status": found["status"], "result": answer}


def _fingerprint(entry: dict) -> str:
    return json.dumps([entry["hash"], entry.get("dependencies", {})], sort_keys=True)


def _execute(root: Path, tool_id: str, entry: dict, arguments: dict, call_id: str = ""):
    request = {"root": str(root), "file": entry["file"], "function": entry["function"],
               "hash": entry["hash"], "arguments": arguments}
    settings = config.load(root)
    limits = settings["run"]
    interpreter = str(root / limits["python"]) if limits["python"] else sys.executable
    environment = _environment(root, settings)
    state.audit(root, "started", tool_id, call_id)
    try:
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "result.json"
            try:
                subprocess.run(
                    [interpreter, "-m", "toolscout.worker", str(output)],
                    input=json.dumps(request), text=True, cwd=root, timeout=limits["timeout"],
                    env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except subprocess.TimeoutExpired:
                raise ToolError(f"Tool took longer than {limits['timeout']} seconds.") from None
            except OSError as error:
                raise ToolError(f"Cannot start the Python set in run.python: {error}") from None
            if not output.exists():
                raise ToolError("Tool process ended without a result.")
            text = output.read_text(encoding="utf-8")
        if len(text) > limits["max_result_chars"]:
            raise ToolError("Tool result is too large.")
        answer = json.loads(text)
        if not answer["ok"]:
            raise ToolError(f"Tool failed: {answer['error']}")
    except ToolError:
        state.audit(root, "failed", tool_id, call_id)
        raise
    state.audit(root, "succeeded", tool_id, call_id)
    return answer["result"]


def _environment(root: Path, settings: dict) -> dict:
    """What tool code sees: your environment, plus run.env_file, minus the hidden names."""
    extra = {}
    if name := settings["run"]["env_file"]:
        try:
            extra = config.read_env_file(root / name)
        except OSError:
            raise ToolError(f"Cannot read run.env_file: {name}") from None
    hidden = PRIVATE_VARIABLES | {settings["server"]["token_env"]} | set(settings["run"]["hide_env"])
    # Variables already set in your environment win over the file.
    return {k: v for k, v in {**extra, **os.environ}.items() if k not in hidden}
