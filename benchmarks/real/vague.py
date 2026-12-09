"""Can search find the right tool for vaguely worded requests? Tries several ideas on the same data.

Ideas compared, at 1,000 tools, on the 200 "hard" requests (and the 200 plain ones, to check nothing gets worse):
- description: today's search, one vector per tool.
- examples: a model writes 5 requests a user might type for each tool, at sync time. A tool scores the best
  match among its description and its examples.
- rewrite: a model turns the request into a short function description before searching (costs one model call
  per search).
- rerank on top, with 20 or 40 candidates.

The example requests are written from each tool's description only. The model never sees the test requests.
Usage: python vague.py
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor

import numpy
import services
from build import HERE, PROJECTS
from measure import QUERIES, save, scores

from toolscout import index, registry, rerank

ROOT = PROJECTS / "1000"
CACHE = HERE / "results" / "vague_cache"
HARD = json.loads((HERE / "queries_hard.json").read_text(encoding="utf-8"))

EXAMPLE_PROMPT = (
    "Here is a function an AI agent can call:\n{tool}\n\n"
    "Write 5 different requests a user might type when this function is what they need. Vary them: some "
    "describe the problem or situation in everyday words without naming the function or its jargon, some "
    'are direct. Under 20 words each. Reply as JSON {{"requests": [...]}}.')
REWRITE_PROMPT = (
    "A user asked an AI agent: {query}\n\nWrite one sentence describing the function the agent should look "
    "for, in the technical words its documentation would use. Reply with the sentence only.")


def chat(prompt: str, json_mode: bool, temperature: float) -> str:
    body = {"model": "gpt-4o-mini", "temperature": temperature, "messages": [{"role": "user", "content": prompt}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    for attempt in range(5):
        try:
            return services.openai("/chat/completions", body, True)["choices"][0]["message"]["content"]
        except Exception:
            if attempt == 4:
                raise
    raise AssertionError


def cached(name: str, make):
    path = CACHE / f"{name}.json"
    if not path.exists():
        path.write_text(json.dumps(make()), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def vectors(name: str, texts: list[str]) -> numpy.ndarray:
    path = CACHE / f"{name}.npy"
    if not path.exists():
        found = numpy.array(services.embed(texts, True), dtype=numpy.float32)
        numpy.save(path, found / numpy.linalg.norm(found, axis=1, keepdims=True))
    return numpy.load(path)


def examples_for(tools: dict) -> dict:
    def one(item):
        tool_id, entry = item
        text = f"{tool_id}: {entry['description'][:600]}"
        try:
            found = json.loads(chat(EXAMPLE_PROMPT.format(tool=text), True, 0.7))["requests"]
            return tool_id, [str(x) for x in found][:5]
        except (ValueError, KeyError, TypeError):
            return tool_id, []

    with ThreadPoolExecutor(8) as pool:
        return dict(pool.map(one, tools.items()))


def reordered(query: str, ranking: list, tools: dict) -> list:
    for attempt in range(4):
        try:
            return rerank.apply(ROOT, query, ranking, tools)
        except rerank.RerankError:
            if attempt == 3:
                raise
    raise AssertionError


def rank(scores_: numpy.ndarray, ids: list[str]) -> list[list[str]]:
    order = numpy.argsort(-scores_, axis=1, kind="stable")
    return [[ids[i] for i in row[:50]] for row in order]


def main() -> None:
    CACHE.mkdir(exist_ok=True)
    tools = registry.load(ROOT)
    ids = sorted(tools)
    examples = cached("examples", lambda: examples_for(tools))
    described = vectors("descriptions", [index._text(i, tools[i]) for i in ids])
    flat = [(ids.index(i), text) for i in ids for text in examples.get(i, [])]
    example_vectors = vectors("examples", [text for _, text in flat])
    owner = numpy.array([position for position, _ in flat])

    data = {"examples_written": sum(len(v) for v in examples.values()),
            "tools_without_examples": sum(not v for v in examples.values())}
    for label, queries in (("hard", HARD), ("plain", [q for q in QUERIES if q["answer"] in tools])):
        answers = [q["answer"] for q in queries]
        asked = vectors(f"queries_{label}", [q["query"] for q in queries])
        rewrites = cached(f"rewrites_{label}", lambda qs=queries: list(ThreadPoolExecutor(8).map(
            lambda item: chat(REWRITE_PROMPT.format(query=json.dumps(item["query"])), False, 0).strip(), qs)))
        rewritten = vectors(f"rewritten_{label}", rewrites)

        def with_examples(query_vectors):
            best = query_vectors @ described.T
            per_example = query_vectors @ example_vectors.T
            for column, position in enumerate(owner):
                numpy.maximum(best[:, position], per_example[:, column], out=best[:, position])
            return best

        both = with_examples(asked)
        runs = {
            "description (today)": rank(asked @ described.T, ids),
            "examples": rank(both, ids),
            "rewrite": rank(rewritten @ described.T, ids),
            "examples + rewrite": rank(numpy.maximum(both, with_examples(rewritten)), ids),
        }
        results = {name: scores(found, answers) for name, found in runs.items()}
        for base in ("description (today)", "examples", "examples + rewrite"):
            for candidates in (20, 40):
                (ROOT / "toolscout.toml").write_text(f'[rerank]\nprovider = "openai"\ncandidates = {candidates}\n')
                try:
                    with ThreadPoolExecutor(4) as pool:
                        reranked = list(pool.map(lambda p: reordered(p[0]["query"], p[1], tools),
                                                 zip(queries, runs[base], strict=True)))
                finally:
                    (ROOT / "toolscout.toml").write_text('embeddings = "openai"\n')
                results[f"{base} + rerank {candidates}"] = scores(reranked, answers)
        data[label] = results
        print(label, json.dumps({k: v["top5"] for k, v in results.items()}, indent=1), flush=True)
    data["leak_check"] = overlap(examples, HARD)
    save("vague", data)


def overlap(examples: dict, queries: list) -> dict:
    """How often an example written for the tool repeats a test request almost word for word."""
    def words(text):
        return set(re.findall(r"[a-z]{3,}", text.lower()))

    close = 0
    for q in queries:
        asked = words(q["query"])
        if any(len(asked & words(e)) / max(1, len(asked | words(e))) > 0.6 for e in examples.get(q["answer"], [])):
            close += 1
    return {"test_requests_with_a_near_copy_among_examples": close, "of": len(queries)}


if __name__ == "__main__":
    main()
