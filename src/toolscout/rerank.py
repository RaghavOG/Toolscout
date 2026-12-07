"""Let a model reorder the best candidates. Off by default.

[rerank] provider = "none" | "openai" | "module:function"
"openai" sends the query plus the candidates' ids and first description lines to base_url.
A custom function takes (query, [(id, description)]) and returns ids, best first.
"""

import json
from pathlib import Path

from toolscout import config, embeddings


class RerankError(Exception):
    pass


def configured(root: Path):
    """Return a function (query, [(id, description)]) -> ids in order, or None when off."""
    provider = config.load(root)["rerank"]["provider"]
    if provider == "none":
        return None
    if provider == "openai":
        return lambda query, candidates: _openai(root, query, candidates)
    custom = config.plugin(root, provider)

    def reorder(query: str, candidates: list):
        try:
            return list(custom(query, candidates))
        except Exception as error:
            raise RerankError(f"{provider} failed: {type(error).__name__}: {error}") from None

    return reorder


def _openai(root: Path, query: str, candidates: list[tuple[str, str]]) -> list[str]:
    settings = config.load(root)["rerank"]
    listing = "\n".join(f"{n}. {tool_id}: {text}" for n, (tool_id, text) in enumerate(candidates, 1))
    body = {
        "model": settings["model"], "temperature": 0,
        "messages": [{"role": "user", "content":
                      f"Request: {json.dumps(query)}\nTools:\n{listing}\n"
                      'Reply as JSON {"best": [numbers of the 5 tools that best fulfil the request, best first]}.'}],
    }
    if settings["json_mode"]:
        body["response_format"] = {"type": "json_object"}
    try:
        content = embeddings.post(root, settings, "/chat/completions", body)["choices"][0]["message"]["content"]
        picked = json.loads(content)["best"]
        # Only numbers that point at a real candidate are used.
        return [candidates[n - 1][0] for n in picked if type(n) is int and 1 <= n <= len(candidates)]
    except (OSError, ValueError, KeyError, TypeError, embeddings.EmbeddingError) as error:
        raise RerankError(f"rerank failed: {error}") from None


def apply(root: Path, query: str, ranking: list[str], tools: dict) -> list[str]:
    """Reorder the top of a ranking. The model can reorder, never add or remove tools."""
    reorder = configured(root)
    if reorder is None:
        return ranking
    top = ranking[:config.load(root)["rerank"]["candidates"]]
    if len(top) < 2:
        return ranking
    lines = {i: (tools[i]["description"].splitlines() or [""])[0] for i in top}
    chosen = [i for i in dict.fromkeys(reorder(query, list(lines.items()))) if i in lines]
    return chosen + [i for i in ranking if i not in chosen]
