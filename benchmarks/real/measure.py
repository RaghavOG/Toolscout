"""Measure accuracy, latency and the network. Usage: python measure.py network|accuracy|search

Every section saves raw numbers to results/<section>.json.
"""

import importlib.util
import json
import logging
import math
import socket
import sqlite3
import ssl
import statistics
import subprocess
import sys
import time
from contextlib import closing
from urllib.parse import urlsplit

import services
from build import HERE, PROJECTS, SIZES

from toolscout import embeddings, index, registry, rerank

QUERIES = json.loads((HERE / "queries.json").read_text(encoding="utf-8"))
RESULTS = HERE / "results"
HOST = json.loads((RESULTS / "load.json").read_text())["pinecone_host"]


def summary(values: list[float]) -> dict:
    ordered = sorted(values)
    if not ordered:
        return {"n": 0}

    def at(q):
        return ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)]

    return {"n": len(ordered), "p50": round(statistics.median(ordered), 1), "p95": round(at(0.95), 1),
            "p99": round(at(0.99), 1), "max": round(ordered[-1], 1)}


def timed(function, *args):
    start = time.perf_counter()
    result = function(*args)
    return result, (time.perf_counter() - start) * 1000


def save(name: str, data) -> None:
    (RESULTS / f"{name}.json").write_text(json.dumps(data, indent=1))
    print(json.dumps(data, indent=1))


def network() -> None:
    hosts = {"OpenAI": "api.openai.com", "Qdrant": urlsplit(services.ENV["QDRANT_CLUSTER_URL"]).hostname,
             "Pinecone": HOST}
    ports = {"Qdrant": urlsplit(services.ENV["QDRANT_CLUSTER_URL"]).port or 443}
    data = {}
    for label, host in hosts.items():
        port = ports.get(label, 443)
        dns, tcp, tls = [], [], []
        for _ in range(10):
            address, ms = timed(lambda h=host, p=port: socket.getaddrinfo(h, p, socket.AF_INET)[0][4])
            dns.append(ms)
            raw, ms = timed(socket.create_connection, address, 10)
            tcp.append(ms)
            secure, ms = timed(lambda r=raw, h=host: ssl.create_default_context().wrap_socket(r, server_hostname=h))
            tls.append(ms)
            secure.close()
        try:
            out = subprocess.run(["tracert", "-d", "-4", "-h", "30", "-w", "700", host],
                                 capture_output=True, text=True, timeout=120).stdout
            rows = [line.split() for line in out.splitlines() if line.strip()[:2].strip().isdigit()]
            answered = [int(r[0]) for r in rows if r[-1].count(".") == 3]
            reached = "Trace complete" in out and bool(rows) and rows[-1][-1].count(".") == 3
            hops = {"hops_listed": len(rows), "hops_that_answered": len(answered),
                    "last_answering_hop": max(answered, default=0), "destination_replied": reached}
        except subprocess.TimeoutExpired:
            hops = {"error": "tracert timed out"}
        data[label] = {"dns_ms": summary(dns), "tcp_ms": summary(tcp), "tls_ms": summary(tls), **hops}
    # Where the Qdrant cluster is, from its address, without recording the address.
    parts = hosts["Qdrant"].split(".")
    data["Qdrant"]["region_hint"] = ".".join(parts[1:-2]) if len(parts) > 3 else "unknown"
    data["Pinecone"]["region_hint"] = "aws us-east-1"
    save("network", data)


def scores(ranked: list[list[str]], answers: list[str]) -> dict:
    positions = [r.index(a) + 1 if a in r else 0 for r, a in zip(ranked, answers, strict=True)]
    total = len(positions)
    return {"n": total, **{f"top{k}": round(100 * sum(0 < p <= k for p in positions) / total, 1) for k in (1, 3, 5, 10)},
            "mrr": round(sum(1 / p for p in positions if p) / total, 3)}


def accuracy() -> None:
    """Ranking quality of each backend, plus the time of every part of a search."""
    answers = [q["answer"] for q in QUERIES]
    texts = [q["query"] for q in QUERIES]
    data: dict = {"parts_ms": {}, "accuracy": {}}
    parts = data["parts_ms"]

    vectors = []
    for label, reuse in (("embed query, new connection", False), ("embed query, kept-alive", True)):
        times = []
        for text in texts:
            vector, ms = timed(services.embed, [text], reuse)
            times.append(ms)
            if not reuse:
                vectors.append(vector[0])
        parts[label] = summary(times)
        print(label, parts[label], flush=True)

    for size in SIZES:
        root = PROJECTS / str(size)
        (root / "toolscout.toml").write_text('embeddings = "openai"\n')
        tools = registry.load(root)
        usable = [n for n, a in enumerate(answers) if a in tools]
        expected = [answers[n] for n in usable]
        entry = data["accuracy"].setdefault(str(size), {})
        index_file = root / ".toolscout" / "index.db"
        index_file.unlink(missing_ok=True)
        index_file.parent.mkdir(exist_ok=True)

        with closing(sqlite3.connect(index_file)) as db, db:
            _, build_ms = timed(index._refresh_keywords, db, tools)
            ranked, times = [], []
            for n in usable:
                result, ms = timed(index._keyword_ranking, db, texts[n])
                ranked.append(result)
                times.append(ms)
            entry["keyword only"] = scores(ranked, expected)
            parts[f"keyword ranking, local, {size} tools"] = summary(times)
            parts[f"keyword index build, {size} tools"] = summary([build_ms])

            # Local vector search with the query vector fixed, to time only the local work.
            original = embeddings.configured
            calls = {}
            embeddings.configured = lambda _, c=calls: ("text-embedding-3-small", lambda items: c["now"](items))
            calls["now"] = lambda items: services.embed(items, True)
            _, first_ms = timed(index._vector_ranking, db, root, tools, texts[0])
            parts[f"first vector search (embeds all), {size} tools"] = summary([first_ms])
            local, times = [], []
            for n in usable:
                calls["now"] = lambda items, v=vectors[n]: [v]
                result, ms = timed(index._vector_ranking, db, root, tools, texts[n])
                local.append(result)
                times.append(ms)
            embeddings.configured = original
            entry["vector, local SQLite"] = scores(local, expected)
            parts[f"vector ranking, local, {size} tools"] = summary(times)
        _, ms = timed(lambda r=root: [registry.load(r) for _ in range(20)])
        parts[f"read tool list file, {size} tools"] = summary([ms / 20])

        databases = {
            "qdrant": lambda v, reuse, s=size: [p["payload"]["tool"] for p in services.qdrant(
                "POST", f"/collections/{services.NAME}-{s}/points/query",
                {"query": v, "limit": 50, "with_payload": True}, reuse)["result"]["points"]],
            "pinecone": lambda v, reuse, s=size: [m["id"] for m in services.pinecone(
                "POST", f"https://{HOST}/query", {"vector": v, "topK": 50, "namespace": f"n{s}"}, reuse)["matches"]],
        }
        for name, query in databases.items():
            for label, reuse in (("new connection", False), ("kept-alive", True)):
                ranked, times = [], []
                for n in usable:
                    result, ms = timed(query, vectors[n], reuse)
                    ranked.append(result)
                    times.append(ms)
                parts[f"{name} query, {label}, {size} tools"] = summary(times)
                print(size, name, label, parts[f"{name} query, {label}, {size} tools"], flush=True)
            entry[f"vector, {name}"] = scores(ranked, expected)

        (root / "toolscout.toml").write_text('rerank = "openai"\n')
        reranked, times, failed = [], [], 0
        for n, ranking in zip(usable, local, strict=True):
            try:
                result, ms = timed(rerank.apply, root, texts[n], ranking, tools)
                times.append(ms)
            except rerank.RerankError:
                result, failed = ranking, failed + 1
            reranked.append(result)
        entry["vector + rerank (gpt-4o-mini)"] = {**scores(reranked, expected), "failed_reranks": failed}
        parts[f"rerank top 20, {size} tools"] = summary(times)
        print(size, entry, flush=True)
    save("accuracy", data)


class Warnings(logging.Handler):
    count = 0

    def emit(self, record):
        Warnings.count += 1


def search() -> None:
    """The real search() call as an agent triggers it, per configuration."""
    logging.getLogger("toolscout").addHandler(Warnings(logging.WARNING))
    setups = {
        "keyword": "",
        "openai vector, local SQLite": 'embeddings = "openai"\n',
        "openai vector + rerank": 'embeddings = "openai"\nrerank = "openai"\n',
        "plugin: qdrant": 'search = "bench_plugins:qdrant"\n',
        "plugin: pinecone": 'search = "bench_plugins:pinecone"\n',
    }
    data: dict = {}
    for size in (500, 1000):
        root = PROJECTS / str(size)
        spec = importlib.util.spec_from_file_location("bench_plugins", root / "bench_plugins.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["bench_plugins"] = module  # one plugin module per project size
        for label, config_text in setups.items():
            (root / "toolscout.toml").write_text(config_text)
            index.search(root, "warm up")
            Warnings.count = 0
            times, hits, targets = [], 0, [q for q in QUERIES if q["answer"] in registry.load(root)][:100]
            for item in targets:
                found, ms = timed(index.search, root, item["query"])
                times.append(ms)
                hits += item["answer"] in [m["id"] for m in found]
            data[f"{label} | {size} tools"] = {**summary(times), "top5": round(100 * hits / len(targets), 1),
                                               "fallback_warnings": Warnings.count}
            print(size, label, data[f"{label} | {size} tools"], flush=True)
        (root / "toolscout.toml").write_text('embeddings = "openai"\n')
    save("search", data)


if __name__ == "__main__":
    {"network": network, "accuracy": accuracy, "search": search}[sys.argv[1]]()
