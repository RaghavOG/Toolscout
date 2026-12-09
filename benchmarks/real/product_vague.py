"""The vague-request fixes measured through the product itself, at 1,000 tools.

search: `sync` writes example requests with gpt-4o-mini and embeds them, then index.search() is scored on the 200
        plain and 200 hard requests, with and without reranking.
agent:  gpt-4o-mini uses the MCP server (stdio) for 100 plain and 100 hard requests. The server's instructions are
        given to the model, as MCP clients do. Compare with results_v4_real.md section 8 (61% right tool, plain).

Usage: python product_vague.py search|agent
"""

import asyncio
import json
import sys
import time

import services  # noqa: F401  (puts the OpenAI key in this process's environment)
from agent import SYSTEM, agent_summary, chat, meta_tools, stdio
from build import HERE, PROJECTS
from fastmcp import Client
from measure import QUERIES, save, scores, summary

from toolscout import index, registry

ROOT = PROJECTS / "1000"
HARD = json.loads((HERE / "queries_hard.json").read_text(encoding="utf-8"))
SETTINGS = '[embeddings]\nprovider = "openai"\n[examples]\nprovider = "openai"\n'
RERANK = '[rerank]\nprovider = "openai"\n'


def sets(tools: dict) -> dict:
    return {"plain": [q for q in QUERIES if q["answer"] in tools], "hard": [q for q in HARD if q["answer"] in tools]}


def search() -> None:
    tools = registry.load(ROOT)
    data: dict = {}
    (ROOT / "toolscout.toml").write_text(SETTINGS)
    try:
        start = time.perf_counter()
        index.prepare(ROOT)
        data["prepare_with_examples_s"] = round(time.perf_counter() - start, 1)
        for label, extra in (("examples", ""), ("examples + rerank", RERANK)):
            (ROOT / "toolscout.toml").write_text(SETTINGS + extra)
            for name, queries in sets(tools).items():
                found, times = [], []
                for q in queries:
                    began = time.perf_counter()
                    found.append([m["id"] for m in index.search(ROOT, q["query"], 10)])
                    times.append((time.perf_counter() - began) * 1000)
                data[f"{label}, {name}"] = {**scores(found, [q["answer"] for q in queries]), "ms": summary(times)}
                print(label, name, data[f"{label}, {name}"], flush=True)
    finally:
        (ROOT / "toolscout.toml").write_text('embeddings = "openai"\n')
    save("product_vague_search", data)


async def through(client, definitions: list, instructions: str, request: str) -> dict:
    messages = [{"role": "system", "content": f"{SYSTEM}\n\n{instructions}"}, {"role": "user", "content": request}]
    used, rounds, start = 0, 0, time.perf_counter()
    while rounds < 8:
        reply = chat(messages, definitions)
        rounds += 1
        used += reply["usage"]["total_tokens"]
        message = reply["choices"][0]["message"]
        messages.append(message)
        if not message.get("tool_calls"):
            break
        for call in message["tool_calls"]:
            arguments = json.loads(call["function"]["arguments"])
            result = await client.call_tool(call["function"]["name"], arguments, raise_on_error=False)
            if call["function"]["name"] == "call_tool" and not result.is_error:
                return {"picked": arguments.get("tool_id"), "tokens": used, "rounds": rounds,
                        "ms": (time.perf_counter() - start) * 1000}
            text = result.content[0].text if result.content else "[]"
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
    return {"picked": None, "tokens": used, "rounds": rounds, "ms": (time.perf_counter() - start) * 1000}


async def agent() -> None:
    tools = registry.load(ROOT)
    data, raw = {}, {}
    for label, settings in (("examples", SETTINGS), ("no examples", 'embeddings = "openai"\n')):
        (ROOT / "toolscout.toml").write_text(settings)
        try:
            async with Client(stdio(ROOT), timeout=120) as client:
                instructions = client.initialize_result.instructions or ""
                definitions = await meta_tools(client)
                for name, queries in sets(tools).items():
                    if label == "no examples" and name == "plain":
                        continue  # plain requests barely change; the hard ones show the search fix alone
                    rows = []
                    for q in queries[:100]:
                        rows.append({**await through(client, definitions, instructions, q["query"]),
                                     "answer": q["answer"], "query": q["query"]})
                    raw[f"{label}, {name}"] = rows
                    data[f"{label}, {name}"] = agent_summary(rows)
                    print(label, name, data[f"{label}, {name}"], flush=True)
        finally:
            (ROOT / "toolscout.toml").write_text('embeddings = "openai"\n')
    save("product_vague_agent_rows", raw)
    save("product_vague_agent", data)


if __name__ == "__main__":
    {"search": search, "agent": lambda: asyncio.run(agent())}[sys.argv[1]]()
