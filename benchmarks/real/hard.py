"""A harder set for the same targets: the person's problem, avoiding the documentation's words."""

import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import services
from build import HERE, PROJECTS
from measure import QUERIES, save, scores

from toolscout import embeddings, index, registry, rerank

STOP = set("a an the to of in on for and or is are be with how can i my it this that do does from if not".split())


def words(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 2}


def write(item: dict, tools: dict) -> dict:
    tool_id, doc = item["answer"], tools[item["answer"]]["description"]
    banned = sorted(set(re.findall(r"[a-z]{4,}", (doc.split("\n\n")[0] + " " + tool_id).lower())))
    prompt = (f"A programmer needs this function but has never heard of it:\n{doc[:400]}\n\n"
              "Write what they would type to an assistant: describe the situation or problem they have, vaguely and "
              f"casually, under 20 words. Avoid these words entirely: {', '.join(banned[:40])}. Reply with the text only.")
    reply = services.openai("/chat/completions", {"model": "gpt-4o-mini", "temperature": 0.9,
                                                  "messages": [{"role": "user", "content": prompt}]})
    return {"query": reply["choices"][0]["message"]["content"].strip().strip('"'), "answer": tool_id}


def main() -> None:
    target = HERE / "queries_hard.json"
    tools = registry.load(PROJECTS / "500")
    if not target.exists():
        with ThreadPoolExecutor(8) as pool:
            target.write_text(json.dumps(list(pool.map(lambda q: write(q, tools), QUERIES)), indent=1), encoding="utf-8")
    hard = json.loads(target.read_text(encoding="utf-8"))
    data: dict = {"word_overlap_with_target_%": {}}
    for label, queries in (("plain", QUERIES), ("hard", hard)):
        shares = [len(words(q["query"]) & words(tools[q["answer"]]["description"])) / max(1, len(words(q["query"])))
                  for q in queries]
        data["word_overlap_with_target_%"][label] = round(100 * sum(shares) / len(shares), 1)
    vectors = services.embed([q["query"] for q in hard], True)
    answers = [q["answer"] for q in hard]
    for size in (500, 1000):
        root = PROJECTS / str(size)
        entries = registry.load(root)
        keyword, vector, reranked = [], [], []
        original = embeddings.configured
        with closing(sqlite3.connect(root / ".toolscout" / "index.db")) as db, db:
            index._refresh_keywords(db, entries)
            for query, v in zip(hard, vectors, strict=True):
                keyword.append(index._keyword_ranking(db, query["query"]))
                embeddings.configured = lambda _, x=v: ("text-embedding-3-small", lambda items: [x])
                vector.append(index._vector_ranking(db, root, entries, query["query"]))
        embeddings.configured = original
        (root / "toolscout.toml").write_text('rerank = "openai"\n')
        with ThreadPoolExecutor(4) as pool:
            reranked = list(pool.map(lambda p, r=root, e=entries: rerank.apply(r, p[0]["query"], p[1], e),
                                     zip(hard, vector, strict=True)))
        (root / "toolscout.toml").write_text('embeddings = "openai"\n')
        data[str(size)] = {"keyword only": scores(keyword, answers), "vector": scores(vector, answers),
                           "vector + rerank": scores(reranked, answers)}
    save("hard", data)


if __name__ == "__main__":
    main()
