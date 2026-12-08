"""Three ways to keep tool vectors in memory: Python lists (current), packed arrays, numpy.

Usage: python vector_forms.py        (Windows; needs numpy and the projects from build.py)

No network: stored vectors and query_vectors.json (made by cache.py) are used. Nothing in
ToolScout is changed; the other two forms are patched in only inside this script's processes.
"""

import ctypes
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from ctypes import wintypes
from pathlib import Path

from toolscout import embeddings, index, registry

HERE = Path(__file__).parent
PROJECTS = HERE / "projects"
MODEL = "text-embedding-3-small"
SIZES = (100, 500, 1000, 5000)  # 5000 repeats the 1,000 vectors five times: cost only, not ranking
FORMS = ("lists", "packed", "numpy", "numpy, 1 thread")


class Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in ("peak_ws", "ws", "q1", "q2", "q3", "q4", "pagefile", "peak_pf", "private")]


def memory_mb() -> tuple[float, float]:
    """(memory reserved for this process alone, memory actually in RAM)."""
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    counters = Counters(cb=ctypes.sizeof(Counters))
    if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise OSError("cannot read process memory")
    return counters.private / 1e6, counters.ws / 1e6


def rows(size: int) -> list[tuple[str, bytes]]:
    folder = PROJECTS / str(min(size, 1000))
    tools = {i for i, t in registry.load(folder).items() if t["status"] == "approved"}
    with closing(sqlite3.connect(folder / ".toolscout" / "index.db")) as db:
        found = [r for r in db.execute("SELECT id, vector FROM vectors WHERE model = ?", (MODEL,)) if r[0] in tools]
    if size > 1000:
        found = [(f"{tool_id}#{copy}", blob) for copy in range(size // 1000) for tool_id, blob in found]
    return found


def build(form: str, found: list):
    """Return (stored vectors, function(query list) -> top 50 ids)."""
    if form == "lists":
        stored = [(i, index._unpack(blob).tolist()) for i, blob in found]
        return stored, lambda query: index._nearest(stored, query)
    if form == "packed":
        stored = [(i, index._unpack(blob)) for i, blob in found]
        return stored, lambda query: index._nearest(stored, index._unpack(index._pack(query)))
    import numpy

    ordered = sorted(found)  # so equal scores come out in id order, as the current code does
    ids = [i for i, _ in ordered]
    matrix = numpy.frombuffer(b"".join(blob for _, blob in ordered), dtype=numpy.float32).reshape(len(ids), -1)

    def nearest(query):
        scores = matrix @ numpy.asarray(query, dtype=numpy.float32)
        return [ids[i] for i in numpy.argsort(-scores, kind="stable")[:50]]

    return (ids, matrix), nearest


def queries() -> dict:
    texts = [q["query"] for q in json.loads((HERE / "queries.json").read_text(encoding="utf-8"))]
    vectors = json.loads((PROJECTS / "query_vectors.json").read_text())
    return {text: index._normalised(vector) for text, vector in zip(texts, vectors, strict=True)}


def median_ms(function, inputs: list) -> float:
    times = []
    for value in inputs:
        start = time.perf_counter()
        function(value)
        times.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(times), 3)


def child(form: str, size: int, memory_only_run: bool = False) -> dict:
    """One form at one size, in a process of its own so memory is not shared between forms."""
    found = rows(size)
    sample = index._unpack(found[0][1]).tolist()
    before, ram_before = memory_mb()  # before the queries are read, so their freed space cannot be reused
    start = time.perf_counter()
    if form.startswith("numpy"):
        import numpy  # noqa: F401
    imported = (time.perf_counter() - start) * 1000
    after_import = memory_mb()[0]
    start = time.perf_counter()
    stored, nearest = build(form, found)
    built = (time.perf_counter() - start) * 1000
    nearest(sample)  # some memory is only taken on first use
    after, ram_after = memory_mb()
    result = {"import_ms": round(imported, 1), "build_ms": round(built, 1), "memory_mb": round(after - before, 1),
              "in_ram_mb": round(ram_after - ram_before, 1), "of_which_import_mb": round(after_import - before, 1)}
    if memory_only_run:
        return result
    asked = queries()
    some = list(asked.values())[:60]
    result["compare_ms"] = median_ms(nearest, some)
    for threads in (1, 8):
        with ThreadPoolExecutor(threads) as pool:
            start = time.perf_counter()
            list(pool.map(nearest, some * 4))
            result[f"comparisons_per_second_{threads}_threads"] = round(len(some) * 4 / (time.perf_counter() - start))
    if size <= 1000:
        result["whole_search_local_ms"] = whole_search(form, size, asked)
    return result


def whole_search(form: str, size: int, asked: dict) -> float:
    """The real search() with this form patched in and the query vector already known."""
    embeddings.configured = lambda _: (MODEL, lambda texts: [asked[t] for t in texts])
    index._numpy = lambda: None  # ToolScout now uses numpy itself when it can; "lists" must stay lists
    if form != "lists":
        index._load_vectors = lambda db, model, tools: build(form, [
            r for r in db.execute("SELECT id, vector FROM vectors WHERE model = ?", (model,)) if r[0] in tools])[1]
        index._nearest = (lambda original: lambda stored, wanted, allowed=None: stored(wanted) if callable(stored)
                          else original(stored, wanted))(index._nearest)
    folder = PROJECTS / str(size)
    index.search(folder, next(iter(asked)))
    return median_ms(lambda text: index.search(folder, text), list(asked))


def same_rankings() -> dict:
    asked = queries()
    data = {}
    for size in (100, 500, 1000):
        found = rows(size)
        current = build("lists", found)[1]
        for form in ("packed", "numpy"):
            other = build(form, found)[1]
            differ = {top: 0 for top in (1, 5, 20)}
            for query in asked.values():
                a, b = current(query), other(query)
                for top in differ:
                    differ[top] += a[:top] != b[:top]
            data[f"{form}, {size} tools"] = {f"requests_where_top{k}_differs": v for k, v in differ.items()} | {
                "requests": len(asked)}
    return data


def memory_only() -> None:
    """Reserved and in-RAM memory for each form, written to results/vector_forms_memory.json."""
    data: dict = {"processors": os.cpu_count()}
    for size in (100, 1000, 5000):
        for form in FORMS:
            environment = dict(os.environ)
            if form.endswith("1 thread"):
                environment["OPENBLAS_NUM_THREADS"] = "1"
            done = subprocess.run([sys.executable, __file__, form, str(size), "memory"], capture_output=True,
                                  text=True, env=environment, check=True)
            data[f"{form} | {size}"] = json.loads(done.stdout.splitlines()[-1])
            print(size, form, data[f"{form} | {size}"], flush=True)
    (HERE / "results" / "vector_forms_memory.json").write_text(json.dumps(data, indent=1))


def main() -> None:
    rounds: dict = {}
    for number in (1, 2, 3):
        for size in SIZES:
            for form in FORMS:
                environment = dict(os.environ)
                if form.endswith("1 thread"):
                    environment["OPENBLAS_NUM_THREADS"] = "1"
                done = subprocess.run([sys.executable, __file__, form, str(size)], capture_output=True, text=True,
                                      env=environment)
                if done.returncode:
                    raise SystemExit(done.stderr)
                rounds.setdefault(f"{form} | {size}", []).append(json.loads(done.stdout.splitlines()[-1]))
        print(f"round {number} done", flush=True)
    summary = {}
    for key, runs in rounds.items():
        summary[key] = {name: {"median": statistics.median(r[name] for r in runs),
                               "low": min(r[name] for r in runs), "high": max(r[name] for r in runs)}
                        for name in runs[0]}
    data = {"same_rankings_as_lists": same_rankings(), "summary_of_3_rounds": summary, "rounds": rounds}
    (HERE / "results" / "vector_forms.json").write_text(json.dumps(data, indent=1))
    print(json.dumps(data["same_rankings_as_lists"], indent=1))
    for key, values in summary.items():
        print(key, {name: v["median"] for name, v in values.items()})


if __name__ == "__main__":
    if sys.argv[1:] == ["memory"]:
        memory_only()
    elif len(sys.argv) > 1:
        print(json.dumps(child(sys.argv[1], int(sys.argv[2]), "memory" in sys.argv[3:])))
    else:
        main()
