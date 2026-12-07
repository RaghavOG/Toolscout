"""Let a small model reorder the best candidates. Off by default.

Switch on in toolscout.toml:   rerank = "openai"
It sends the query plus the candidates' ids and first description lines to OpenAI.
"""

import json
import tomllib
import urllib.request
from pathlib import Path

from toolscout import embeddings

MODEL = "gpt-4o-mini"
CANDIDATES = 20
TIMEOUT_SECONDS = 15


class RerankError(Exception):
    pass


def configured(root: Path):
    """Return a function (query, [(id, description)]) -> ids in order, or None when off."""
    path = root / "toolscout.toml"
    choice = tomllib.loads(path.read_text(encoding="utf-8")).get("rerank", "none") if path.exists() else "none"
    if choice == "none":
        return None
    if choice == "openai":
        return lambda query, candidates: _openai(root, query, candidates)
    raise RerankError(f'rerank must be "none" or "openai", not "{choice}"')


def _openai(root: Path, query: str, candidates: list[tuple[str, str]]) -> list[str]:
    listing = "\n".join(f"{n}. {tool_id}: {text}" for n, (tool_id, text) in enumerate(candidates, 1))
    body = {
        "model": MODEL, "temperature": 0, "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content":
                      f"Request: {json.dumps(query)}\nTools:\n{listing}\n"
                      'Reply as JSON {"best": [numbers of the 5 tools that best fulfil the request, best first]}.'}],
    }
    try:
        request = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions", data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {embeddings._api_key(root)}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            content = json.load(response)["choices"][0]["message"]["content"]
        picked = json.loads(content)["best"]
        # Only numbers that point at a real candidate are used.
        return [candidates[n - 1][0] for n in picked if type(n) is int and 1 <= n <= len(candidates)]
    except (OSError, ValueError, KeyError, TypeError, embeddings.EmbeddingError) as error:
        raise RerankError(f"rerank failed: {error}") from None


def apply(root: Path, query: str, ranking: list[str], tools: dict) -> list[str]:
    """Reorder the top of a ranking. The model can reorder, never add or remove tools."""
    reorder = configured(root)
    top = ranking[:CANDIDATES]
    if reorder is None or len(top) < 2:
        return ranking
    lines = {i: (tools[i]["description"].splitlines() or [""])[0] for i in top}
    chosen = [i for i in dict.fromkeys(reorder(query, list(lines.items()))) if i in lines]
    return chosen + [i for i in ranking if i not in chosen]
