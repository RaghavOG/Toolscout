"""Search over approved tools: vectors when switched on, otherwise BM25 keywords.

Merging the two with Reciprocal Rank Fusion scored worse than vectors alone on the
benchmark (benchmarks/results_v2.md), so keywords are only the fallback.

Approved tools and their vectors are kept in memory. Each search only checks whether
toolscout.tools.json changed, so `toolscout block` or `sync` in another terminal still
takes effect on the next search. .toolscout/index.db keeps the vectors between runs;
deleting it loses nothing.

With numpy installed (pip install "toolscout[fast]") the vectors are held and compared with
it; without it, plain Python lists do the same job, slower and with more memory.

To use your own search engine or vector database set [search] provider = "module:function".
It receives (query, {tool id: text}, limit) and returns ids, best first.
"""

import hashlib
import logging
import math
import os
import re
import sqlite3
import threading
import time
import weakref
from array import array
from collections import OrderedDict
from contextlib import closing
from itertools import islice
from pathlib import Path

from toolscout import config, embeddings, examples, registry, rerank

log = logging.getLogger(__name__)

# After the tools could not be embedded, use keywords for this long before trying again.
RETRY_SECONDS = 10
# Settings that numpy's maths library reads, once, when numpy is first imported.
THREAD_VARIABLES = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")


class _Catalog:
    """The approved tools as of one version of the tool list file."""

    def __init__(self, stamp: tuple, tools: dict, root: Path | None = None):
        self.stamp, self.tools, self.root = stamp, tools, root
        self.texts = {i: _text(i, t) for i, t in tools.items()}
        self.model, self.vectors = None, None
        self.failed, self.retry_at = None, 0.0  # the model that last failed, and when to try it again
        self.words = None
        self.vector_lock, self.word_lock = threading.Lock(), threading.Lock()

    def keyword_ranking(self, query: str, allowed: set | None = None) -> list[str]:
        with self.word_lock:
            if self.words is None:
                self.words = sqlite3.connect(":memory:", check_same_thread=False)
                weakref.finalize(self, self.words.close)
                _refresh_keywords(self.words, self.tools, self.examples())
            return _keyword_ranking(self.words, query, allowed)

    def load_vectors(self, root: Path, model: str, embed) -> tuple:
        """Return (vectors, how many tools had to be embedded just now)."""
        with self.vector_lock:
            if self.model == model:
                return self.vectors, 0
            if self.failed == model and time.monotonic() < self.retry_at:
                raise embeddings.EmbeddingError("the tools could not be embedded a moment ago")
            try:
                with closing(sqlite3.connect(config.directory(root) / "index.db")) as db:
                    embedded = _store_vectors(db, self.tools, model, embed, self.examples())
                    self.vectors = _load_vectors(db, model, self.tools)
            except embeddings.EmbeddingError:
                self.failed, self.retry_at = model, time.monotonic() + RETRY_SECONDS
                raise
            self.model = model
            return self.vectors, embedded

    def examples(self) -> dict:
        return examples.known(self.root, self.tools) if self.root is not None else {}

    def forget(self) -> None:
        """Build the vectors and keywords again on the next search: the examples changed."""
        with self.vector_lock:
            self.model = self.vectors = None
        with self.word_lock:
            if self.words is not None:
                self.words.close()
            self.words = None


_catalogs: dict[Path, _Catalog] = {}
_catalog_lock = threading.Lock()
_queries: OrderedDict = OrderedDict()
_query_lock = threading.Lock()


class _Matrix:
    """All the vectors as one numpy block. A tool's first row is its description; any others are its examples."""

    def __init__(self, numpy, rows: list[tuple[str, bytes]]):
        # Equal scores then come out in id order, as with lists. Stable, so each tool's description stays first.
        rows = sorted(rows, key=lambda row: row[0])
        self.numpy = numpy
        row_ids = [tool_id for tool_id, _ in rows]
        self.ids = list(dict.fromkeys(row_ids))
        # Where each tool's rows start, or None when every tool has one row.
        self.starts = None if len(self.ids) == len(row_ids) else numpy.array(
            [i for i, tool_id in enumerate(row_ids) if i == 0 or row_ids[i - 1] != tool_id])
        self.block = numpy.frombuffer(b"".join(blob for _, blob in rows), dtype=numpy.float32).reshape(len(rows), -1)

    def _per_tool(self, scores):
        """The average of the description's score and the best example's, or the description's alone."""
        np = self.numpy
        described = scores[self.starts]
        others = scores.copy()
        others[self.starts] = -np.inf
        best_example = np.maximum.reduceat(others, self.starts)
        return np.where(np.isfinite(best_example), (described + best_example) / 2, described)

    def nearest(self, wanted: list[float], allowed: set | None = None) -> list[str]:
        # einsum, not @: with @ two identical vectors can score differently in the last digit.
        scores = self.numpy.einsum("ij,j->i", self.block, self.numpy.asarray(wanted, dtype=self.numpy.float32))
        if self.starts is not None:
            scores = self._per_tool(scores)
        order = self.numpy.argsort(-scores, kind="stable")
        if allowed is None:
            return [self.ids[i] for i in order[:50]]
        return list(islice((self.ids[i] for i in order if self.ids[i] in allowed), 50))


def _numpy():
    """numpy if it is installed and loads, otherwise None."""
    try:
        import numpy
    except ModuleNotFoundError:
        return None
    except ImportError as error:  # installed but broken, or blocked by the system
        log.warning("numpy could not be loaded, comparing vectors without it: %s", error)
        return None
    return numpy


def use_one_thread(root: Path) -> None:
    """Load numpy with one thread. For ToolScout's own server process, never inside your app.

    By default numpy's maths library sets memory aside for every processor (about 500 MB on a
    16 processor laptop) for threads that search never uses. Does nothing if you have set a
    thread count yourself, or if the built-in vector search is off.
    """
    if any(name in os.environ for name in THREAD_VARIABLES):
        return
    if config.load(root)["search"]["provider"] != "builtin" or config.load(root)["embeddings"]["provider"] == "none":
        return
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    try:
        _numpy()
    finally:
        del os.environ["OPENBLAS_NUM_THREADS"]  # tools run by the server keep their usual threads


def search(root: Path, query: str, limit: int = 0, allow=None, parameters: bool = False) -> list[dict]:
    """allow(tool entry) says which tools this caller may see. Left out, all approved tools.

    parameters=True adds each tool's parameters, so an agent can call it without loading it first.
    """
    settings = config.load(root)["search"]
    limit = max(1, min(limit or settings["limit"], settings["max_limit"]))
    catalog = _catalog(root)
    # Filtered before the ranking is cut short, so hidden tools do not crowd out permitted ones.
    allowed = None if allow is None else {i for i, entry in catalog.tools.items() if allow(entry)}
    if allowed is not None and not allowed:
        return []
    ranking = _custom_ranking(root, settings["provider"], catalog, query, allowed)
    if ranking is None:
        try:
            ranking = _cached_vector_ranking(root, catalog, query, settings["query_cache"], allowed)
        except embeddings.EmbeddingError as error:
            log.warning("vector search unavailable, using keywords only: %s", error)
            ranking = []
        ranking = ranking or catalog.keyword_ranking(query, allowed)
    try:
        ranking = rerank.apply(root, query, ranking, catalog.tools)
    except rerank.RerankError as error:
        log.warning("keeping the original order: %s", error)
    # When everything fits in one answer, leave nothing out: the agent can judge a handful of tools itself.
    usable = [i for i in catalog.tools if allowed is None or i in allowed]
    if settings["provider"] == "builtin" and len(usable) <= limit:
        ranking = [*ranking, *(i for i in usable if i not in ranking)]
    found = [{"id": i, "description": catalog.tools[i]["description"].split("\n")[0]} for i in ranking[:limit]]
    if parameters:
        for match in found:
            entry = catalog.tools[match["id"]]
            match["parameters"] = entry["parameters"]["properties"]
            match["required"] = entry["parameters"]["required"]
            if entry["writes"]:
                match["needs_approval"] = True
    return found


def prepare(root: Path) -> int:
    """Do the slow work now, so no search has to wait for it. Returns how many tools were embedded."""
    catalog = _catalog(root)
    if config.load(root)["search"]["provider"] != "builtin" or not catalog.tools:
        return 0
    if examples.generate(root, catalog.tools):
        catalog.forget()
    provider = embeddings.configured(root)
    if provider is None:
        catalog.keyword_ranking("")
        return 0
    return catalog.load_vectors(root, *provider)[1]


def warm(root: Path) -> None:
    """prepare() in the background, for a server that is starting."""

    def run():
        try:
            prepare(root)
        except Exception as error:  # a search will try again and report it
            log.warning("search is not ready yet: %s", error)

    threading.Thread(target=run, name="toolscout-warm", daemon=True).start()


def _catalog(root: Path) -> _Catalog:
    """The cached tools, read again only when the tool list file has changed."""
    key = root.absolute()
    with _catalog_lock:
        stamp = _stamp(root)
        catalog = _catalogs.get(key)
        if catalog is None or catalog.stamp != stamp:
            # Each entry carries its id, so a search filter can tell tools apart by name.
            tools = {i: {**t, "id": i} for i, t in registry.load(root).items() if t["status"] == "approved"}
            catalog = _catalogs[key] = _Catalog(stamp, tools, root)
        return catalog


def _stamp(root: Path) -> tuple:
    try:
        found = (root / registry.MANIFEST).stat()
    except FileNotFoundError:
        return ()
    # ToolScout replaces the file when it writes, so the file number changes too.
    return found.st_mtime_ns, found.st_size, found.st_ino


def _custom_ranking(root: Path, provider: str, catalog: _Catalog, query: str,
                    allowed: set | None = None) -> list[str] | None:
    """Your own search backend, or None to use the built-in one."""
    if provider == "builtin":
        return None
    backend = config.plugin(root, provider)
    try:
        # The backend always gets every approved tool, so it can keep its own index in step.
        # For a caller who may not use them all, it is asked for more before the others are removed.
        usable = catalog.tools if allowed is None else allowed
        found = backend(query, dict(catalog.texts), 50 if len(usable) == len(catalog.tools) else len(catalog.tools))
        # Whatever the backend says, only approved tools this caller may use are ever returned.
        return [i for i in dict.fromkeys(found) if i in usable][:50]
    except Exception as error:
        log.warning("%s failed, using the built-in search: %s", provider, error)
        return None


def _cached_vector_ranking(root: Path, catalog: _Catalog, query: str, query_cache: int,
                           allowed: set | None = None) -> list[str]:
    provider = embeddings.configured(root)
    if provider is None or not catalog.tools:
        return []
    model, embed = provider
    vectors = catalog.load_vectors(root, model, embed)[0]
    return _nearest(vectors, _query_vector((root.absolute(), model, query), embed, query_cache), allowed)


def _query_vector(key: tuple, embed, size: int) -> list[float]:
    """The vector of a request, remembered for requests worded exactly the same."""
    with _query_lock:
        if size and key in _queries:
            _queries.move_to_end(key)
            return _queries[key]
    vector = _normalised(embed([key[-1]])[0])
    with _query_lock:
        if size:
            _queries[key] = vector
        while len(_queries) > size:
            _queries.popitem(last=False)
    return vector


def _text(tool_id: str, entry: dict) -> str:
    words = tool_id.replace(":", " ").replace(".", " ").replace("_", " ")
    parameters = " ".join(entry["parameters"]["properties"]).replace("_", " ")
    return f"{words}\n{entry['description']}\n{parameters}"


def _refresh_keywords(db, tools: dict, extra: dict | None = None) -> None:
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(id UNINDEXED, text, tokenize='porter unicode61')")
    stored = dict(db.execute("SELECT id, text FROM words"))
    extra = extra or {}
    wanted = {i: "\n".join([_text(i, t), *extra.get(i, [])]) for i, t in tools.items()}
    stale = [(i,) for i in stored if stored[i] != wanted.get(i)]
    db.executemany("DELETE FROM words WHERE id = ?", stale)
    db.executemany("INSERT INTO words VALUES (?, ?)",
                   [(i, text) for i, text in wanted.items() if stored.get(i) != text])


def _keyword_ranking(db, query: str, allowed: set | None = None) -> list[str]:
    # Runs of ASCII letters and digits, and of anything outside ASCII, so every language can be searched.
    terms = re.findall(r"[A-Za-z0-9\u0080-\U0010ffff]+", query)
    if not terms:
        return []
    match = " OR ".join(f'"{term}"' for term in terms)
    rows = db.execute("SELECT id FROM words WHERE words MATCH ? ORDER BY bm25(words), id", (match,))
    return list(islice((row[0] for row in rows if allowed is None or row[0] in allowed), 50))


def _store_vectors(db, tools: dict, model: str, embed, extra: dict | None = None) -> int:
    """Embed the tools that are new, reworded or have new examples since the last time. Returns how many tools."""
    db.execute("CREATE TABLE IF NOT EXISTS tool_vectors (id TEXT, model TEXT, n INTEGER, hash TEXT, vector BLOB, "
               "PRIMARY KEY (id, model, n))")
    stored = dict(db.execute("SELECT id, hash FROM tool_vectors WHERE model = ? AND n = 0", (model,)))
    extra = extra or {}
    texts = {i: [_text(i, t), *extra.get(i, [])] for i, t in tools.items()}
    hashes = {i: hashlib.sha256("\x00".join(found).encode()).hexdigest() for i, found in texts.items()}
    todo = [i for i in tools if stored.get(i) != hashes[i]]
    flat = [(i, n, text) for i in todo for n, text in enumerate(texts[i])]
    # Ask the model before writing, so the file is not locked while we wait.
    vectors = embed([text for _, _, text in flat]) if flat else []
    if len(vectors) != len(flat):
        raise embeddings.EmbeddingError(f"asked for {len(flat)} vectors, got {len(vectors)}")
    db.executemany("DELETE FROM tool_vectors WHERE id = ?", [(i,) for i in stored if i not in tools or i in todo])
    db.executemany("INSERT OR REPLACE INTO tool_vectors VALUES (?, ?, ?, ?, ?)",
                   [(i, model, n, hashes[i], _pack(vector)) for (i, n, _), vector in zip(flat, vectors, strict=True)])
    db.commit()
    return len(todo)


def _load_vectors(db, model: str, tools: dict) -> "_Matrix | list[tuple[str, list[float]]]":
    rows = [row for row in db.execute("SELECT id, vector FROM tool_vectors WHERE model = ? ORDER BY id, n", (model,))
            if row[0] in tools]
    numpy = _numpy()
    # One block needs every vector to be the same length.
    if numpy is not None and len({len(blob) for _, blob in rows}) == 1:
        return _Matrix(numpy, rows)
    # Plain lists use more memory than packed arrays but compare about a third faster.
    return [(tool_id, _unpack(blob).tolist()) for tool_id, blob in rows]


def _nearest(vectors: "_Matrix | list", wanted: list[float], allowed: set | None = None) -> list[str]:
    if isinstance(vectors, _Matrix):
        return vectors.nearest(wanted, allowed)
    described: dict[str, float] = {}
    best_example: dict[str, float] = {}
    for tool_id, vector in vectors:  # each tool's description first, then its examples
        if allowed is None or tool_id in allowed:
            score = math.sumprod(wanted, vector)
            if tool_id not in described:
                described[tool_id] = score
            elif score > best_example.get(tool_id, -math.inf):
                best_example[tool_id] = score
    # Averaged, not the best of the two: on the benchmark this helped both vague and plainly worded requests,
    # while taking the best made plain ones worse (benchmarks/results_v8_vague.md).
    scores = {i: (s + best_example[i]) / 2 if i in best_example else s for i, s in described.items()}
    return sorted(scores, key=lambda i: (-scores[i], i))[:50]


def _vector_ranking(db, root: Path, tools: dict, query: str) -> list[str]:
    """Vector search with nothing cached in memory. The benchmarks use it."""
    provider = embeddings.configured(root)
    if provider is None or not tools:
        return []
    model, embed = provider
    _store_vectors(db, tools, model, embed)
    return _nearest(_load_vectors(db, model, tools), _normalised(embed([query])[0]))


def _normalised(vector: list[float]) -> list[float]:
    return _unpack(_pack(vector)).tolist()


def _pack(vector: list[float]) -> bytes:
    """Store at length 1, so a dot product is the cosine similarity."""
    length = math.hypot(*vector) or 1.0
    return array("f", (value / length for value in vector)).tobytes()


def _unpack(blob: bytes) -> array:
    values = array("f")
    values.frombytes(blob)
    return values
