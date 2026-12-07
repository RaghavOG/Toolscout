"""Approve every tool, embed them once, and upload the vectors to Qdrant and Pinecone."""

import json
import time

import services
from build import HERE, PROJECTS, SIZES

from toolscout import index, registry

PLUGIN = '''
import sys
sys.path.insert(0, r"{here}")
import services

SIZE = {size}
REUSE = False


def qdrant(query, tools, limit):
    vector = services.embed([query], REUSE)[0]
    found = services.qdrant("POST", f"/collections/{{services.NAME}}-{{SIZE}}/points/query",
                            {{"query": vector, "limit": limit, "with_payload": True}}, REUSE)
    return [point["payload"]["tool"] for point in found["result"]["points"]]


def pinecone(query, tools, limit):
    vector = services.embed([query], REUSE)[0]
    found = services.pinecone("POST", "https://{host}/query",
                              {{"vector": vector, "topK": limit, "namespace": f"n{{SIZE}}"}}, REUSE)
    return [match["id"] for match in found["matches"]]
'''


def pinecone_host() -> str:
    names = [i["name"] for i in services.pinecone("GET", services.PINECONE_API + "/indexes")["indexes"]]
    if services.NAME not in names:
        services.pinecone("POST", services.PINECONE_API + "/indexes", {
            "name": services.NAME, "dimension": 1536, "metric": "cosine",
            "spec": {"serverless": {"cloud": "aws", "region": "us-east-1"}}})
    for _ in range(60):
        found = services.pinecone("GET", f"{services.PINECONE_API}/indexes/{services.NAME}")
        if found["status"]["ready"]:
            return found["host"]
        time.sleep(2)
    raise RuntimeError("Pinecone index not ready")


def main() -> None:
    numbers: dict = {}
    host = pinecone_host()
    vectors_by_text: dict = {}
    for size in SIZES:
        root = PROJECTS / str(size)
        tools = registry.load(root)
        for entry in tools.values():
            entry["status"] = "approved"
        registry.save(root, tools)
        ids = sorted(tools)
        texts = [index._text(i, tools[i]) for i in ids]

        start = time.perf_counter()
        vectors = services.embed(texts, reuse=True)
        embed_seconds = time.perf_counter() - start
        vectors_by_text.update(zip(texts, vectors, strict=True))

        name = f"{services.NAME}-{size}"
        existing = [c["name"] for c in services.qdrant("GET", "/collections")["result"]["collections"]]
        if name not in existing:
            services.qdrant("PUT", f"/collections/{name}", {"vectors": {"size": 1536, "distance": "Cosine"}})
        start = time.perf_counter()
        for offset in range(0, len(ids), 100):
            services.qdrant("PUT", f"/collections/{name}/points?wait=true", {"points": [
                {"id": offset + n, "vector": v, "payload": {"tool": i}}
                for n, (i, v) in enumerate(zip(ids[offset:offset + 100], vectors[offset:offset + 100], strict=True))]}, True)
        qdrant_seconds = time.perf_counter() - start

        start = time.perf_counter()
        for offset in range(0, len(ids), 100):
            services.pinecone("POST", f"https://{host}/vectors/upsert", {"namespace": f"n{size}", "vectors": [
                {"id": i, "values": v}
                for i, v in zip(ids[offset:offset + 100], vectors[offset:offset + 100], strict=True)]}, True)
        accepted = time.perf_counter() - start
        for _ in range(90):  # Pinecone makes writes visible a little later
            stats = services.pinecone("POST", f"https://{host}/describe_index_stats", {}, True)
            if stats["namespaces"].get(f"n{size}", {}).get("vectorCount", 0) >= size:
                break
            time.sleep(1)
        visible = time.perf_counter() - start

        (root / "bench_plugins.py").write_text(PLUGIN.format(here=HERE, size=size, host=host), encoding="utf-8")
        numbers[size] = {"embed_s": embed_seconds, "qdrant_upload_s": qdrant_seconds,
                         "pinecone_upload_s": accepted, "pinecone_visible_s": visible,
                         "text_chars": sum(map(len, texts))}
        print(size, {k: round(v, 2) for k, v in numbers[size].items()}, flush=True)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "load.json").write_text(json.dumps({"pinecone_host": host, "sizes": numbers}, indent=1))


if __name__ == "__main__":
    main()
