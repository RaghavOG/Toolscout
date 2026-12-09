"""Example requests for each tool, so search can match how people actually ask.

People describe their problem ("my customer was charged twice"), while tool descriptions use the developer's words
("refund a duplicate payment"). Search compares a request with each tool's description AND its example requests,
and a tool scores its best match. Two sources:

- Written by you: @tool(examples=["charged twice", ...]). Always used, even with vector search off.
- Written by a model when a tool is approved: [examples] provider = "openai" | "module:function". Off by default,
  so nothing leaves your machine unasked. Kept in .toolscout/examples.json and written again only when a tool's
  description or parameters change.

Examples only change the order of search results. They never change what a tool does or who may call it.
"""

import hashlib
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from toolscout import config, embeddings

log = logging.getLogger(__name__)

FILE = "examples.json"
MAX_CHARS = 200
PROMPT = (
    "Here is a function an AI agent can call:\n{tool}\n\n"
    "Write {count} different requests a user might type when this function is what they need. Vary them: some "
    "describe the problem or situation in everyday words without naming the function or its jargon, some "
    'are direct. Under 20 words each. Reply as JSON {{"requests": [...]}}.')
_lock = threading.Lock()


class ExampleError(Exception):
    pass


def configured(root: Path):
    """A function (tool_id, description) -> [requests], or None when off."""
    settings = config.load(root)["examples"]
    provider = settings["provider"]
    if provider == "none":
        return None
    if provider == "openai":
        return lambda tool_id, description: _openai(root, settings, tool_id, description)
    custom = config.plugin(root, provider)
    return lambda tool_id, description: list(custom(tool_id, description))


def known(root: Path, tools: dict) -> dict[str, list[str]]:
    """The examples to search with: yours first, then any written by a model that still match the tool."""
    stored = _read(root) if config.load(root)["examples"]["provider"] != "none" else {}
    found = {}
    for tool_id, entry in tools.items():
        mine = list(entry.get("examples", []))
        saved = stored.get(tool_id)
        made = saved["requests"] if saved and saved.get("key") == _key(root, tool_id, entry) else []
        if both := list(dict.fromkeys(mine + made)):
            found[tool_id] = both
    return found


def generate(root: Path, tools: dict) -> int:
    """Write examples for the tools that have none, or whose description changed. Returns how many tools."""
    write = configured(root)
    if write is None:
        return 0
    with _lock:
        stored = _read(root)
        todo = [(i, e) for i, e in tools.items() if stored.get(i, {}).get("key") != _key(root, i, e)]
        if not todo:
            return 0

        def one(item):
            tool_id, entry = item
            try:
                return tool_id, _clean(write(tool_id, _describe(tool_id, entry)), config.load(root)["examples"]["count"])
            except Exception as error:  # this tool is tried again next time
                log.warning("no example requests for %s: %s", tool_id, error)
                return tool_id, None

        with ThreadPoolExecutor(config.load(root)["examples"]["workers"]) as pool:
            made = [(i, found) for i, found in pool.map(one, todo) if found is not None]
        for tool_id, found in made:
            stored[tool_id] = {"key": _key(root, tool_id, tools[tool_id]), "requests": found}
        # Tools that are gone are forgotten.
        _write(root, {i: v for i, v in stored.items() if i in tools})
        return len(made)


def _describe(tool_id: str, entry: dict) -> str:
    parameters = ", ".join(entry["parameters"]["properties"]) or "none"
    return f"{tool_id}: {entry['description'][:1000]}\nParameters: {parameters}"


def _key(root: Path, tool_id: str, entry: dict) -> str:
    settings = config.load(root)["examples"]
    text = json.dumps([_describe(tool_id, entry), settings["provider"], settings["model"], settings["count"]])
    return hashlib.sha256(text.encode()).hexdigest()


def _clean(found, count: int) -> list[str]:
    if not isinstance(found, list):
        raise ExampleError("expected a list of requests")
    texts = [" ".join(str(item).split())[:MAX_CHARS] for item in found if isinstance(item, str)]
    return list(dict.fromkeys(t for t in texts if t))[:count]


def _openai(root: Path, settings: dict, tool_id: str, description: str) -> list[str]:
    body = {"model": settings["model"], "temperature": 0.7, "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": PROMPT.format(tool=description, count=settings["count"])}]}
    try:
        content = embeddings.post(root, settings, "/chat/completions", body)["choices"][0]["message"]["content"]
        return json.loads(content)["requests"]
    except (OSError, ValueError, KeyError, TypeError, embeddings.EmbeddingError) as error:
        raise ExampleError(f"request failed: {error}") from None


def _read(root: Path) -> dict:
    path = config.directory(root) / FILE
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(root: Path, data: dict) -> None:
    path = config.directory(root) / FILE
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)
