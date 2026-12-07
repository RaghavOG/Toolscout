"""Check a call, then hand it to the worker process."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from toolscout import registry
from toolscout.registry import ToolError

TIMEOUT_SECONDS = 30


def call(root: Path, tool_id: str, arguments: dict):
    entry = registry.approved(root, tool_id)
    if entry["writes"]:
        # Per-call approval arrives in week 5. Until then, writes never run.
        raise ToolError("This tool changes data and per-call approval is not built yet.")
    registry.check_arguments(entry["parameters"], arguments)
    request = {"root": str(root), "file": entry["file"], "function": entry["function"],
               "hash": entry["hash"], "arguments": arguments}
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "result.json"
        try:
            subprocess.run(
                [sys.executable, "-m", "toolscout.worker", str(output)],
                input=json.dumps(request), text=True, cwd=root, timeout=TIMEOUT_SECONDS,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            raise ToolError(f"Tool took longer than {TIMEOUT_SECONDS} seconds.") from None
        if not output.exists():
            raise ToolError("Tool process ended without a result.")
        answer = json.loads(output.read_text(encoding="utf-8"))
    if not answer["ok"]:
        raise ToolError(f"Tool failed: {answer['error']}")
    return answer["result"]
