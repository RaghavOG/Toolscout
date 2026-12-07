"""Second round: larger embedding model and model reranking, on enriched descriptions.

    python benchmarks/experiments2.py            dev requests only (choose here)
    python benchmarks/experiments2.py --held-out also report the held-out half
"""

import argparse
import json
import math
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from toolscout import embeddings

sys.path.insert(0, str(Path(__file__).parent))
import dataset
from experiments import EXAMPLES
from run import manifest, score

RERANK_MODEL = "gpt-4o-mini"


def api(path: str, body: dict) -> dict:
    request = urllib.request.Request(
        f"https://api.openai.com/v1/{path}", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {embeddings._api_key(Path.cwd())}", "Content-Type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except OSError:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def embed(model: str, texts: list[str]) -> list:
    out = []
    for start in range(0, len(texts), 100):
        data = api("embeddings", {"model": model, "input": texts[start:start + 100]})["data"]
        for item in sorted(data, key=lambda d: d["index"]):
            length = math.hypot(*item["embedding"])
            out.append([v / length for v in item["embedding"]])
    return out


def rank(model: str, tools: dict, queries: list[str]) -> list[list[str]]:
    ids = list(tools)
    texts = [f"{i.split(':')[1].replace('_', ' ')}\n{tools[i]['description']}" for i in ids]
    vectors = embed(model, texts)
    return [[i for _, i in sorted(((-math.sumprod(q, v), i) for i, v in zip(ids, vectors, strict=True)))[:50]]
            for q in embed(model, queries)]


def rerank(query: str, candidates: list[str], tools: dict) -> list[str]:
    listing = "\n".join(f"{n}. {i.split(':')[1]}: {tools[i]['description'].splitlines()[0]}"
                        for n, i in enumerate(candidates, 1))
    answer = api("chat/completions", {
        "model": RERANK_MODEL, "temperature": 0, "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content":
                      f'Request: "{query}"\nTools:\n{listing}\n'
                      'Reply as JSON {"best": [numbers of the 5 tools that best fulfil the request, best first]}.'}]})
    picked = json.loads(answer["choices"][0]["message"]["content"]).get("best", [])
    first = list(dict.fromkeys(candidates[n - 1] for n in picked if isinstance(n, int) and 1 <= n <= len(candidates)))
    return first + [c for c in candidates if c not in first]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--held-out", action="store_true")
    parser.add_argument("--plain", action="store_true", help="no generated example requests")
    args = parser.parse_args()
    tools = manifest(500)
    examples = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    enriched = {i: {**t, "description": t["description"] + "\n" + "\n".join(examples.get(i, []))} for i, t in tools.items()}
    if args.plain:
        enriched = tools
    halves = {"dev": dataset.requests()[0::2]}
    if args.held_out:
        halves["held out"] = dataset.requests()[1::2]

    for half, pairs in halves.items():
        queries, answers = [q for q, _ in pairs], [a for _, a in pairs]
        print(f"=== {half} ({len(pairs)} requests)")

        def report(label, ranked, answers=answers):
            s = score(ranked, answers)
            top10 = sum(a in r[:10] for r, a in zip(ranked, answers, strict=True)) / len(answers)
            top20 = sum(a in r[:20] for r, a in zip(ranked, answers, strict=True)) / len(answers)
            print(f"{label:<28} first {s['top1']:.0%}  top5 {s['top5']:.0%}  top10 {top10:.0%}  top20 {top20:.0%}")

        for model in ("text-embedding-3-small", "text-embedding-3-large"):
            ranked = rank(model, enriched, queries)
            report(model, ranked)
            with ThreadPoolExecutor(5) as pool:
                reranked = list(pool.map(lambda pair: rerank(pair[0], pair[1][:20], enriched) + pair[1][20:],
                                         zip(queries, ranked, strict=True)))
            report(f"{model} + rerank", reranked)
            if half == "dev" and model.endswith("small"):
                print("--- misses (wanted -> got first three)")
                for query, answer, found in zip(queries, answers, ranked, strict=True):
                    if answer not in found[:5]:
                        got = ", ".join(i.split(":")[1] for i in found[:3])
                        print(f"  {query!r}: {answer.split(':')[1]} -> {got}")


if __name__ == "__main__":
    main()
