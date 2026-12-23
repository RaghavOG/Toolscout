"""Runs one tool in a separate process. This is isolation from the server, not a sandbox.

The request arrives on stdin. The answer goes to a file, so anything the
function prints cannot be mistaken for the result.
"""

import asyncio
import dataclasses
import datetime
import decimal
import enum
import importlib.machinery
import inspect
import json
import sys
import traceback
import types
import uuid
from pathlib import Path, PurePath

from toolscout.scanner import code_hash, source_roots
from toolscout.sdk import Caller


class LibrariesFirst:
    """When a project file nobody reviewed has the name of an installed library, import the library.

    A reviewed file still wins, as it did when it was read. This matters for what libraries import
    themselves, which the scanner does not follow.
    """

    def __init__(self, sources: list[str], installed: list[str], reviewed: set[Path]):
        self.sources, self.installed, self.reviewed = sources, installed, reviewed

    def find_spec(self, name, path=None, target=None):
        if path is not None:
            return None
        find = importlib.machinery.PathFinder.find_spec
        ours = find(name, self.sources)
        if ours is None or not ours.has_location or Path(ours.origin) in self.reviewed:
            return None
        return find(name, self.installed)


def run(request: dict):
    root = Path(request["root"])
    path = root / request["file"]
    data = path.read_bytes()
    # Check and run the same bytes, so the file cannot change in between.
    if code_hash(data) != request["hash"]:
        raise RuntimeError("code changed since approval")
    # The same folders the scanner followed imports from, so the code that was read is the code that runs.
    sources = source_roots(root)
    source = next((s for s in reversed(sources) if path.is_relative_to(s)), root)
    name = ".".join(path.relative_to(source).with_suffix("").parts)
    module = types.ModuleType(name)
    module.__file__ = str(path)
    module.__package__ = name.rpartition(".")[0]
    folders = [str(folder) for folder in sources]
    reviewed = {root / file for file in [request["file"], *request["dependencies"]]}
    sys.meta_path.insert(0, LibrariesFirst(folders, list(sys.path), reviewed))
    sys.path[:0] = folders
    sys.modules[name] = module
    exec(compile(data, str(path), "exec"), module.__dict__)
    arguments = dict(request["arguments"])
    if given := request.get("caller"):  # set by the server, never taken from the agent
        arguments[given["parameter"]] = Caller(given["user_id"], tuple(given["roles"]))
    result = getattr(module, request["function"])(**arguments)
    return asyncio.run(result) if inspect.iscoroutine(result) else result


def plain(value):
    """Turn the usual return types into JSON. Anything else is refused by name, not guessed at."""
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, (decimal.Decimal, uuid.UUID, PurePath, datetime.timedelta)):
        return str(value)  # text keeps every digit of a Decimal
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=str)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {field.name: getattr(value, field.name) for field in dataclasses.fields(value)}
    if callable(dump := getattr(value, "model_dump", None)):  # Pydantic and SQLModel
        return dump(mode="json")
    raise TypeError(f"a tool cannot return a {type(value).__name__}. Return text, numbers, lists or dicts")


def main() -> None:
    request = json.load(sys.stdin)
    try:
        answer = json.dumps({"ok": True, "result": run(request)}, default=plain)
    except BaseException as error:
        answer = json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}",
                             "trace": traceback.format_exc()[-8000:]})
    Path(sys.argv[1]).write_text(answer, encoding="utf-8")


if __name__ == "__main__":
    main()
