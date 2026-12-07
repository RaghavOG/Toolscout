"""Search over approved tools: vectors when switched on, otherwise BM25 keywords.

Merging the two with Reciprocal Rank Fusion scored worse than vectors alone on the
benchmark (benchmarks/results_v2.md), so keywords are only the fallback.

The index in .toolscout/index.db is a cache. Deleting it loses nothing.

To use your own search engine or vector database set [search] provider = "module:function".
It receives (query, {tool id: text}, limit) and returns ids, best first.
"""

import hashlib
import logging
import math
import re
import sqlite3
from array import array
from contextlib import closing
from pathlib import Path

from toolscout import config, embeddings, registry, rerank

log = logging.getLogger(__name__)


def search(root: Path, query: str, limit: int = 0) -> list[dict]:
    settings = config.load(root)["search"]
    limit = max(1, min(limit or settings["limit"], settings["max_limit"]))
    tools = {i: t for i, t in registry.load(root).items() if t["status"] == "approved"}
    ranking = _custom_ranking(root, settings["provider"], tools, query)
    if ranking is None:
        with closing(sqlite3.connect(config.directory(root) / "index.db")) as db, db:
            _refresh_keywords(db, tools)
            try:
                ranking = _vector_ranking(db, root, tools, query)
            except embeddings.EmbeddingError as error:
                log.warning("vector search unavailable, using keywords only: %s", error)
                ranking = []
            ranking = ranking or _keyword_ranking(db, query)
    try:
        ranking = rerank.apply(root, query, ranking, tools)
    except rerank.RerankError as error:
        log.warning("keeping the original order: %s", error)
    return [{"id": i, "description": tools[i]["description"].split("\n")[0]}
            for i in ranking[:limit]]


def _custom_ranking(root: Path, provider: str, tools: dict, query: str) -> list[str] | None:
    """Your own search backend, or None to use the built-in one."""
    if provider == "builtin":
        return None
    backend = config.plugin(root, provider)
    try:
        found = backend(query, {i: _text(i, t) for i, t in tools.items()}, 50)
        # Whatever the backend says, only approved tools are ever returned.
        return [i for i in dict.fromkeys(found) if i in tools]
    except Exception as error:
        log.warning("%s failed, using the built-in search: %s", provider, error)
        return None


def _text(tool_id: str, entry: dict) -> str:
    words = tool_id.replace(":", " ").replace(".", " ").replace("_", " ")
    parameters = " ".join(entry["parameters"]["properties"]).replace("_", " ")
    return f"{words}\n{entry['description']}\n{parameters}"


def _refresh_keywords(db, tools: dict) -> None:
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(id UNINDEXED, text, tokenize='porter unicode61')")
    stored = dict(db.execute("SELECT id, text FROM words"))
    wanted = {i: _text(i, t) for i, t in tools.items()}
    stale = [(i,) for i in stored if stored[i] != wanted.get(i)]
    db.executemany("DELETE FROM words WHERE id = ?", stale)
    db.executemany("INSERT INTO words VALUES (?, ?)",
                   [(i, text) for i, text in wanted.items() if stored.get(i) != text])


def _keyword_ranking(db, query: str) -> list[str]:
    terms = re.findall(r"[A-Za-z0-9]+", query)
    if not terms:
        return []
    match = " OR ".join(f'"{term}"' for term in terms)
    rows = db.execute("SELECT id FROM words WHERE words MATCH ? ORDER BY bm25(words), id LIMIT 50", (match,))
    return [row[0] for row in rows]


def _vector_ranking(db, root: Path, tools: dict, query: str) -> list[str]:
    provider = embeddings.configured(root)
    if provider is None or not tools:
        return []
    model, embed = provider
    db.execute("CREATE TABLE IF NOT EXISTS vectors (id TEXT, model TEXT, hash TEXT, vector BLOB, PRIMARY KEY (id, model))")
    stored = dict(db.execute("SELECT id, hash FROM vectors WHERE model = ?", (model,)))
    texts = {i: _text(i, t) for i, t in tools.items()}
    hashes = {i: hashlib.sha256(text.encode()).hexdigest() for i, text in texts.items()}
    db.executemany("DELETE FROM vectors WHERE id = ?", [(i,) for i in stored if i not in tools])
    # Only new or reworded tools are embedded again.
    todo = [i for i in tools if stored.get(i) != hashes[i]]
    if todo:
        for tool_id, vector in zip(todo, embed([texts[i] for i in todo]), strict=True):
            db.execute("INSERT OR REPLACE INTO vectors VALUES (?, ?, ?, ?)",
                       (tool_id, model, hashes[tool_id], _pack(vector)))
        db.commit()
    wanted = _unpack(_pack(embed([query])[0]))
    scores = {tool_id: math.sumprod(wanted, _unpack(blob))
              for tool_id, blob in db.execute("SELECT id, vector FROM vectors WHERE model = ?", (model,))}
    return sorted(scores, key=lambda i: (-scores[i], i))[:50]


def _pack(vector: list[float]) -> bytes:
    """Store at length 1, so a dot product is the cosine similarity."""
    length = math.hypot(*vector) or 1.0
    return array("f", (value / length for value in vector)).tobytes()


def _unpack(blob: bytes) -> array:
    values = array("f")
    values.frombytes(blob)
    return values
