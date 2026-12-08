"""Before and after numbers for the search cache.

Usage: python cache.py <label> local|first|real|mcp   (one section per run, so no cache carries over)

To measure another version of the code, set PYTHONPATH to its src folder.
"""

import asyncio
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time

import services
from agent import NO_LIMITS, SCOUT, load_test
from build import PROJECTS, SIZES
from measure import QUERIES, RESULTS, summary, timed

from toolscout import embeddings, index, registry

MODEL = "text-embedding-3-small"
VECTORS = PROJECTS / "query_vectors.json"
VECTOR = 'embeddings = "openai"\n'

FIRST_SEARCH = """
import time; from pathlib import Path; from toolscout import index
start = time.perf_counter(); index.search(Path('.'), 'read the lines of a file')
print((time.perf_counter() - start) * 1000)
"""
MEMORY = """
import json, sys, tracemalloc; from pathlib import Path; from toolscout import embeddings, index
tracemalloc.start()
vector = json.loads(Path(sys.argv[1]).read_text())[0]
before = tracemalloc.get_traced_memory()[0]
embeddings.configured = lambda _: ('text-embedding-3-small', lambda texts: [vector])
index.search(Path('.'), 'read a file')
print((tracemalloc.get_traced_memory()[0] - before) / 1e6)
"""


def configure(root, text: str) -> None:
    (root / "toolscout.toml").write_text(text)


def inside(root, code: str, *args) -> float:
    done = subprocess.run([sys.executable, "-c", code, *args], cwd=root, capture_output=True, text=True, check=True)
    return float(done.stdout.split()[-1])


def fingerprint(rankings: list) -> str:
    return hashlib.sha256(json.dumps(rankings).encode()).hexdigest()[:16]


def local() -> dict:
    """search() with the query vector already known, so only ToolScout's own work is timed."""
    if not VECTORS.exists():
        VECTORS.write_text(json.dumps(services.embed([q["query"] for q in QUERIES], True)))
    vectors = dict(zip((q["query"] for q in QUERIES), json.loads(VECTORS.read_text()), strict=True))
    original = embeddings.configured
    data: dict = {}
    for size in SIZES:
        root = PROJECTS / str(size)
        for label, text in (("vector", VECTOR), ("keyword", "")):
            configure(root, text)
            embeddings.configured = original
            targets = [q["query"] for q in QUERIES if q["answer"] in registry.load(root)]
            index.search(root, targets[0])  # makes sure the tools are embedded
            if text:
                embeddings.configured = lambda _: (MODEL, lambda texts: [vectors[t] for t in texts])
            times = [timed(index.search, root, q)[1] for _ in range(3) for q in targets]
            ranked = [[m["id"] for m in index.search(root, q, 20)] for q in targets]
            data[f"{label}, {size} tools"] = {**summary(times), "top20_fingerprint": fingerprint(ranked)}
            print(size, label, data[f"{label}, {size} tools"], flush=True)
        configure(root, VECTOR)
        data[f"memory kept after one search, {size} tools, MB"] = round(inside(root, MEMORY, str(VECTORS)), 1)
    embeddings.configured = original
    return data


def first() -> dict:
    """An empty cache: how long the setup command takes, then the first search in a new process."""
    root = PROJECTS / "1000"
    configure(root, VECTOR)
    setup, search = [], []
    for _ in range(3):
        (root / ".toolscout" / "index.db").unlink(missing_ok=True)
        start = time.perf_counter()
        subprocess.run([*SCOUT, str(root), "sync"], check=True, capture_output=True)
        setup.append((time.perf_counter() - start) * 1000)
        search.append(inside(root, FIRST_SEARCH))
        print(setup[-1], search[-1], flush=True)
    return {"sync command, empty cache, 1000 tools": summary(setup), "first search afterwards": summary(search)}


def real() -> dict:
    """search() with OpenAI: 100 requests the first time, then the same 100 again."""
    root = PROJECTS / "1000"
    configure(root, VECTOR)
    index.search(root, "warm up")
    targets = [q["query"] for q in QUERIES if q["answer"] in registry.load(root)][:100]
    data = {}
    for label in ("new wording", "same wording again"):
        data[label] = summary([timed(index.search, root, q)[1] for q in targets])
        print(label, data[label], flush=True)
    return data


async def mcp() -> dict:
    """The HTTP server with several callers at once."""
    root = PROJECTS / "1000"
    data: dict = {}
    for label, text in (("keyword", ""), ("vector", VECTOR)):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        configure(root, text + f"[server]\nport = {port}\n" + NO_LIMITS)
        token = secrets.token_urlsafe(32)
        server = subprocess.Popen([*SCOUT, str(root), "mcp", "--transport", "http"],
                                  env={**os.environ, "TOOLSCOUT_TOKEN": token},
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        url = f"http://127.0.0.1:{port}/mcp"
        try:
            for _ in range(150):
                try:
                    socket.create_connection(("127.0.0.1", port), 0.2).close()
                    break
                except OSError:
                    time.sleep(0.2)
            time.sleep(3)
            result = await load_test(url, token, "search_tools", lambda n: {"query": "open a file"}, 1, 1)
            data[f"{label}: first search 3 s after start"] = result["p50"]
            for workers in (1, 5, 20, 50):
                # A unique ending keeps every request new, so no query cache can help.
                result = await load_test(url, token, "search_tools",
                                         lambda n, w=workers: {"query": f"{QUERIES[n]['query']} [{w}-{n}]"}, 100, workers)
                data[f"{label}: new wording, {workers} callers"] = result
                print(label, "new", workers, result, flush=True)
            await load_test(url, token, "search_tools", lambda n: {"query": QUERIES[n]["query"]}, 20, 1)
            for workers in (1, 20, 50):
                result = await load_test(url, token, "search_tools",
                                         lambda n: {"query": QUERIES[n % 20]["query"]}, 100, workers)
                data[f"{label}: repeated wording, {workers} callers"] = result
                print(label, "repeated", workers, result, flush=True)
        finally:
            server.terminate()
            server.wait(timeout=20)
    configure(root, VECTOR)
    return data


if __name__ == "__main__":
    name, section = sys.argv[1], sys.argv[2]
    found = {"local": local, "first": first, "real": real, "mcp": lambda: asyncio.run(mcp())}[section]()
    (RESULTS / f"cache_{name}_{section}.json").write_text(json.dumps(found, indent=1))
    print(json.dumps(found, indent=1))
