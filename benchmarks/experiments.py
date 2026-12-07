"""Try search changes one at a time. Uses your .env key.

Even-numbered requests are for choosing settings (dev); odd ones are only reported (held out).
"""

import json
import re
import sqlite3
import sys
import urllib.request
from contextlib import closing
from pathlib import Path

from toolscout import embeddings, index

sys.path.insert(0, str(Path(__file__).parent))
import dataset  # noqa: E402
from run import manifest, score  # noqa: E402

SIZE = 500
EXAMPLES = Path(__file__).parent / "examples_v1.json"
CHAT_MODEL = "gpt-4o-mini"
STOPWORDS = set("a an and are at be by can do for from has have i in is it its me my of on or our that the their "
                "them there they this to us we what when where which who with".split())
cache: dict = {}


def embed(texts):
    missing = [t for t in dict.fromkeys(texts) if t not in cache]
    if missing:
        cache.update(zip(missing, embeddings._embed_openai(Path.cwd(), missing), strict=True))
    return [cache[t] for t in texts]


def generate_examples(tools: dict) -> dict:
    """Ask a model for sample requests per tool. It never sees the test requests."""
    done = json.loads(EXAMPLES.read_text(encoding="utf-8")) if EXAMPLES.exists() else {}
    todo = [i for i in tools if i not in done]
    for start in range(0, len(todo), 20):
        batch = {i: tools[i]["description"] for i in todo[start:start + 20]}
        prompt = ("For each tool id below, write 3 short requests a person might type that need exactly that tool. "
                  "Use varied everyday words and synonyms. Reply with a JSON object mapping each id to a list of 3 strings.\n"
                  + json.dumps(batch))
        request = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps({"model": CHAT_MODEL, "response_format": {"type": "json_object"},
                             "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"Authorization": f"Bearer {embeddings._api_key(Path.cwd())}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            answer = json.loads(json.load(response)["choices"][0]["message"]["content"])
        done.update({i: [str(x) for x in answer[i]] for i in batch if isinstance(answer.get(i), list)})
        EXAMPLES.write_text(json.dumps(done, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return done


def without_stopwords(query: str) -> str:
    return " ".join(w for w in re.findall(r"[A-Za-z0-9]+", query) if w.lower() not in STOPWORDS)


def weighted(keyword: list, vector: list, weight: float) -> list:
    scores: dict = {}
    for ranking, factor in ((vector, 1.0), (keyword, weight)):
        if factor:
            for position, tool_id in enumerate(ranking, start=1):
                scores[tool_id] = scores.get(tool_id, 0) + factor / (60 + position)
    return sorted(scores, key=lambda i: (-scores[i], i))


def rankings(tools: dict, queries: list, clean: bool):
    embeddings.configured = lambda _: ("openai", embed)
    with closing(sqlite3.connect(":memory:")) as db:
        index._refresh_keywords(db, tools)
        keyword = [index._keyword_ranking(db, without_stopwords(q) if clean else q) for q, _ in queries]
        vector = [index._vector_ranking(db, Path.cwd(), tools, q) for q, _ in queries]
    return keyword, vector


def main() -> None:
    queries = dataset.requests()
    answers = [a for _, a in queries]
    plain = manifest(SIZE)
    examples = generate_examples(plain)
    print(f"tools with generated examples: {sum(i in examples for i in plain)}/{len(plain)}")
    enriched = {i: {**t, "description": t["description"] + "\n" + "\n".join(examples.get(i, []))}
                for i, t in plain.items()}
    embed([q for q, _ in queries])

    def report(label, ranked):
        parts = []
        for name, half in (("dev", slice(0, None, 2)), ("held out", slice(1, None, 2))):
            s = score(ranked[half], answers[half])
            parts.append(f"{name}: first {s['top1']:.0%} top5 {s['top5']:.0%}")
        print(f"{label:<42} " + " | ".join(parts))

    for tools_name, tools in (("plain", plain), ("enriched", enriched)):
        for clean in (False, True):
            keyword, vector = rankings(tools, queries, clean)
            name = f"{tools_name}{', no filler words' if clean else ''}"
            report(f"{name}: keyword", keyword)
            if not clean:
                report(f"{name}: vector", vector)
            for weight in (0.1, 0.25, 0.5, 1.0):
                report(f"{name}: combined w={weight}", [weighted(k, v, weight) for k, v in zip(keyword, vector, strict=True)])


if __name__ == "__main__":
    main()
