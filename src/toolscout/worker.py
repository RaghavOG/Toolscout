"""Runs one tool in a separate process. This is isolation from the server, not a sandbox.

The request arrives on stdin. The answer goes to a file, so anything the
function prints cannot be mistaken for the result.
"""

import asyncio
import inspect
import json
import sys
import types
from pathlib import Path

from toolscout.scanner import code_hash
from toolscout.sdk import Caller


def run(request: dict):
    root = Path(request["root"])
    path = root / request["file"]
    data = path.read_bytes()
    # Check and run the same bytes, so the file cannot change in between.
    if code_hash(data) != request["hash"]:
        raise RuntimeError("code changed since approval")
    name = ".".join(Path(request["file"]).with_suffix("").parts)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    module.__package__ = name.rpartition(".")[0]
    sys.path.insert(0, str(root))
    sys.modules[name] = module
    exec(compile(data, str(path), "exec"), module.__dict__)
    arguments = dict(request["arguments"])
    if given := request.get("caller"):  # set by the server, never taken from the agent
        arguments[given["parameter"]] = Caller(given["user_id"], tuple(given["roles"]))
    result = getattr(module, request["function"])(**arguments)
    return asyncio.run(result) if inspect.iscoroutine(result) else result


def main() -> None:
    request = json.load(sys.stdin)
    try:
        answer = json.dumps({"ok": True, "result": run(request)})
    except BaseException as error:
        answer = json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"})
    Path(sys.argv[1]).write_text(answer, encoding="utf-8")


if __name__ == "__main__":
    main()
