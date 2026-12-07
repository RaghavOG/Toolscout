"""Measure search quality, speed and prompt size.

    python benchmarks/run.py            keyword search only, no network
    python benchmarks/run.py --openai   also vector and combined (uses your .env key)
"""

import argparse
import json
import random
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from toolscout import embeddings, index, registry

sys.path.insert(0, str(Path(__file__).parent))
import dataset  # noqa: E402

QUALITY_SIZES = (100, 500)
SPEED_SIZES = (100, 500, 5000)


def manifest(size: int) -> dict:
    return {t["id"]: {**t, "file": "none.py", "function": t["id"].split(":")[1], "status": "approved"}
            for t in dataset.catalogue(size)}


def score(rankings: list[list[str]], answers: list[str]) -> dict:
    positions = [r.index(a) + 1 if a in r else None for r, a in zip(rankings, answers, strict=True)]
    total = len(positions)
    return {
        "top1": sum(p == 1 for p in positions) / total,
        "top5": sum(p is not None and p <= 5 for p in positions) / total,
        "mrr": sum(1 / p for p in positions if p) / total,
    }


def quality(size: int, queries: list, provider) -> dict:
    tools = manifest(size)
    assert not any("_region" in i for i in tools), "quality tests need unique tools"
    answers = [answer for _, answer in queries]
    root = Path(tempfile.mkdtemp())
    results = {}
    with closing(sqlite3.connect(root / "index.db")) as db, db:
        index._refresh_keywords(db, tools)
        keyword = [index._keyword_ranking(db, q) for q, _ in queries]
        results["keyword"] = score(keyword, answers)
        if provider:
            original = embeddings.configured
            embeddings.configured = lambda _: provider
            try:
                vector = [index._vector_ranking(db, root, tools, q) for q, _ in queries]
            finally:
                embeddings.configured = original
            results["vector"] = score(vector, answers)
            results["combined"] = score([index.fuse([k, v]) for k, v in zip(keyword, vector)], answers)
    shutil.rmtree(root, ignore_errors=True)
    return results


def speed(size: int, queries: list) -> tuple[float, float]:
    """Median local time of a real search() call, with random vectors instead of a model."""
    root = Path(tempfile.mkdtemp())
    registry.save(root, manifest(size))
    generator = random.Random(0)

    def fake(texts):
        return [[generator.gauss(0, 1) for _ in range(1536)] for _ in texts]

    original = embeddings.configured
    times = {}
    try:
        for label, provider in (("keyword", None), ("combined", ("random", fake))):
            embeddings.configured = lambda _, p=provider: p
            index.search(root, "warm up")  # builds the index
            samples = []
            for query, _ in queries[:20]:
                start = time.perf_counter()
                index.search(root, query)
                samples.append((time.perf_counter() - start) * 1000)
            times[label] = statistics.median(samples)
    finally:
        embeddings.configured = original
        shutil.rmtree(root, ignore_errors=True)
    return times["keyword"], times["combined"]


def tokens(text: str) -> int:
    return len(text) // 4  # rough estimate, not a tokenizer


def prompt_size(size: int) -> tuple[int, int]:
    def schema(t):
        return {"name": t["id"], "description": t["description"], "inputSchema": t["parameters"]}

    tools = dataset.catalogue(size)
    everything = tokens(json.dumps([schema(t) for t in tools]))
    # What ToolScout adds instead: 3 tool definitions, 5 search results, 1 loaded schema.
    fixed = 300
    results = tokens(json.dumps([{"id": t["id"], "description": t["description"]} for t in tools[:5]]))
    return everything, fixed + results + tokens(json.dumps(schema(tools[0])))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--openai", action="store_true")
    parser.add_argument("--out", help="also write the report to this file")
    args = parser.parse_args()
    queries = dataset.requests()
    assert all(answer in {t["id"] for t in dataset.catalogue(100)} for _, answer in queries)

    provider = None
    if args.openai:
        cache: dict = {}
        root = Path.cwd()

        def embed(texts):
            missing = [t for t in dict.fromkeys(texts) if t not in cache]
            if missing:
                cache.update(zip(missing, embeddings._embed_openai(root, missing)))
            return [cache[t] for t in texts]

        embed([q for q, _ in queries])  # all queries in one batch
        provider = (embeddings.OPENAI_MODEL, embed)

    lines = [f"Requests: {len(queries)}. Tools are synthetic.", "",
             "## Quality", "", "| Tools | Method | Right tool first | In top 5 | MRR |", "|---|---|---|---|---|"]
    for size in QUALITY_SIZES:
        for method, s in quality(size, queries, provider).items():
            lines.append(f"| {size} | {method} | {s['top1']:.0%} | {s['top5']:.0%} | {s['mrr']:.2f} |")
    lines += ["", "## Local search time (median, no model or network time)", "",
              "| Tools | Keyword | Combined |", "|---|---|---|"]
    for size in SPEED_SIZES:
        keyword, combined = speed(size, queries)
        lines.append(f"| {size} | {keyword:.0f} ms | {combined:.0f} ms |")
    lines += ["", "## Prompt size (estimated at 4 characters per token)", "",
              "| Tools | All loaded | With ToolScout | Smaller by |", "|---|---|---|---|"]
    for size in SPEED_SIZES:
        everything, ours = prompt_size(size)
        lines.append(f"| {size} | {everything:,} | {ours:,} | {1 - ours / everything:.1%} |")
    report = "\n".join(lines) + "\n"
    print(report)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
