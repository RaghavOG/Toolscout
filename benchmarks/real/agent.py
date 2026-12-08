"""MCP server latency, concurrency, token cost and a real model doing the requests.

Usage: python agent.py mcp|tokens|agent
"""

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import time

import services
from build import PROJECTS
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from measure import QUERIES, save, summary

from toolscout import registry

MODEL = "gpt-4o-mini"
SCOUT = [sys.executable, "-m", "toolscout.cli", "--root"]
# The load tests send hundreds of requests as one caller, so their servers run without limits.
NO_LIMITS = "[limits]\ncalls_per_minute = 0\ncalls_per_day = 0\nconcurrent_calls = 0\n"
SYSTEM = ("Fulfil the request by calling the one function that does it. Pass empty strings for values you "
          "do not know. Do not ask questions.")


async def clock(awaitable):
    start = time.perf_counter()
    result = await awaitable
    return result, (time.perf_counter() - start) * 1000


def stdio(root):
    return StdioTransport(sys.executable, ["-m", "toolscout.cli", "--root", str(root), "mcp"],
                          env=dict(os.environ), cwd=str(root), log_file=root / ".toolscout" / "server.log")


async def exercise(client, label: str, data: dict, targets: list) -> None:
    steps = {"search_tools": [], "load_tool": [], "call_tool": []}
    for item in targets:
        _, ms = await clock(client.call_tool("search_tools", {"query": item["query"]}))
        steps["search_tools"].append(ms)
        _, ms = await clock(client.call_tool("load_tool", {"tool_id": item["answer"]}))
        steps["load_tool"].append(ms)
        _, ms = await clock(client.call_tool("call_tool", {"tool_id": item["answer"], "arguments": {}},
                                             raise_on_error=False))
        steps["call_tool"].append(ms)
    for step, values in steps.items():
        data[f"{label}: {step}"] = summary(values)
        print(label, step, data[f"{label}: {step}"], flush=True)


async def load_test(url: str, token: str, tool: str, arguments_for, count: int, workers: int) -> dict:
    """`workers` separate clients, `count` requests between them."""
    times, errors = [], 0
    queue = list(range(count))

    async def worker():
        nonlocal errors
        async with Client(url, auth=token, timeout=120) as client:
            while queue:
                n = queue.pop()
                start = time.perf_counter()
                try:
                    result = await client.call_tool(tool, arguments_for(n), raise_on_error=False)
                    errors += bool(result.is_error)
                except Exception:
                    errors += 1
                times.append((time.perf_counter() - start) * 1000)

    start = time.perf_counter()
    await asyncio.gather(*(worker() for _ in range(workers)))
    seconds = time.perf_counter() - start
    return {**summary(times), "errors": errors, "per_second": round(count / seconds, 2)}


async def mcp() -> None:
    root = PROJECTS / "1000"
    tools = registry.load(root)
    targets = [q for q in QUERIES if q["answer"] in tools][:40]
    data: dict = {}
    for label, text in (("keyword", ""), ("vector", 'embeddings = "openai"\n')):
        (root / "toolscout.toml").write_text(text)
        starts = []
        for _ in range(5):
            start = time.perf_counter()
            async with Client(stdio(root), timeout=120) as client:
                await client.list_tools()
                starts.append((time.perf_counter() - start) * 1000)
        data[f"stdio {label}: server start to ready"] = summary(starts)
        async with Client(stdio(root), timeout=120) as client:
            await exercise(client, f"stdio {label}", data, targets)

        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        (root / "toolscout.toml").write_text(text + f"[server]\nport = {port}\n" + NO_LIMITS)
        token = secrets.token_urlsafe(32)
        server = subprocess.Popen(SCOUT + [str(root), "mcp", "--transport", "http"],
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
            async with Client(url, auth=token, timeout=120) as client:
                await exercise(client, f"http {label}", data, targets)
            for workers in (1, 5, 20, 50):
                result = await load_test(url, token, "search_tools",
                                         lambda n: {"query": QUERIES[n % len(QUERIES)]["query"]}, 100, workers)
                data[f"http {label}: search, {workers} callers"] = result
                print(workers, result, flush=True)
            if label == "keyword":
                for workers in (1, 5, 20):
                    result = await load_test(url, token, "call_tool",
                                             lambda n: {"tool_id": targets[n % len(targets)]["answer"], "arguments": {}},
                                             60, workers)
                    data[f"http: call_tool, {workers} callers"] = result
                    print("call", workers, result, flush=True)
        finally:
            server.terminate()
            server.wait(timeout=20)
    (root / "toolscout.toml").write_text('embeddings = "openai"\n')
    save("mcp", data)


def chat(messages: list, tools: list) -> dict:
    for attempt in range(6):
        try:
            return services.openai("/chat/completions",
                                   {"model": MODEL, "temperature": 0, "messages": messages, "tools": tools})
        except OSError as error:
            if getattr(error, "code", 0) != 429 or attempt == 5:
                raise
            time.sleep(2 ** attempt * 2)


def direct_tools(entries: dict) -> tuple[list, dict]:
    """Every tool given to the model at once, the way you would without ToolScout."""
    names, definitions = {}, []
    for number, (tool_id, entry) in enumerate(sorted(entries.items())):
        name = f"{tool_id.split(':')[1][:50]}_{number}"
        names[name] = tool_id
        definitions.append({"type": "function", "function": {
            "name": name, "description": f"{tool_id.split(':')[0]}: {entry['description']}"[:1024],
            "parameters": entry["parameters"]}})
    return definitions, names


async def meta_tools(client) -> list:
    return [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.inputSchema}}
            for t in await client.list_tools()]


async def tokens() -> None:
    data: dict = {}
    message = [{"role": "user", "content": "hello"}]
    bare = services.openai("/chat/completions", {"model": MODEL, "messages": message, "max_tokens": 1})["usage"]
    data["no tools"] = bare["prompt_tokens"]
    async with Client(stdio(PROJECTS / "100"), timeout=120) as client:
        data["ToolScout, 4 tools (any catalogue size)"] = chat(message, await meta_tools(client))["usage"]["prompt_tokens"]
    all_100 = registry.load(PROJECTS / "100")
    data["all 100 tools loaded"] = chat(message, direct_tools(all_100)[0])["usage"]["prompt_tokens"]
    five_hundred = registry.load(PROJECTS / "500")
    for count in (128, 129):
        some = dict(list(five_hundred.items())[:count])
        try:
            data[f"all {count} tools loaded"] = chat(message, direct_tools(some)[0])["usage"]["prompt_tokens"]
        except OSError as error:
            data[f"all {count} tools loaded"] = f"refused by the API (HTTP {getattr(error, 'code', '?')})"
    per_tool = (data["all 100 tools loaded"] - data["no tools"]) / 100
    for count in (500, 1000):
        data[f"all {count} tools, ESTIMATE"] = round(data["no tools"] + per_tool * count)
    save("tokens", data)


async def through_scout(client, definitions: list, request: str) -> dict:
    messages = [{"role": "system", "content": SYSTEM + " Find it with search_tools first."},
                {"role": "user", "content": request}]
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
            text = result.content[0].text if result.content else "[]"
            if call["function"]["name"] == "call_tool" and not result.is_error:
                return {"picked": arguments.get("tool_id"), "tokens": used, "rounds": rounds,
                        "ms": (time.perf_counter() - start) * 1000}
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
    return {"picked": None, "tokens": used, "rounds": rounds, "ms": (time.perf_counter() - start) * 1000}


def directly(definitions: list, names: dict, request: str) -> dict:
    start = time.perf_counter()
    reply = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": request}], definitions)
    calls = reply["choices"][0]["message"].get("tool_calls")
    return {"picked": names.get(calls[0]["function"]["name"]) if calls else None, "tokens": reply["usage"]["total_tokens"],
            "rounds": 1, "ms": (time.perf_counter() - start) * 1000}


def agent_summary(rows: list) -> dict:
    return {"n": len(rows), "right_tool_%": round(100 * sum(r["picked"] == r["answer"] for r in rows) / len(rows), 1),
            "no_call": sum(r["picked"] is None for r in rows),
            "tokens_avg": round(sum(r["tokens"] for r in rows) / len(rows)),
            "model_rounds_avg": round(sum(r["rounds"] for r in rows) / len(rows), 1), "ms": summary([r["ms"] for r in rows])}


async def agent() -> None:
    data, raw = {}, {}
    small = registry.load(PROJECTS / "100")
    in_small = [q for q in QUERIES if q["answer"] in small]
    large = registry.load(PROJECTS / "1000")
    in_large = [q for q in QUERIES if q["answer"] in large][:100]

    definitions, names = direct_tools(small)
    rows = [{**directly(definitions, names, q["query"]), "answer": q["answer"]} for q in in_small]
    raw["direct 100"], data["all tools loaded, 100 tools"] = rows, agent_summary(rows)
    print(data["all tools loaded, 100 tools"], flush=True)

    for size, targets in (("100", in_small), ("1000", in_large)):
        for label, text in (("vector", 'embeddings = "openai"\n'),
                            ("vector + rerank", 'embeddings = "openai"\nrerank = "openai"\n')):
            root = PROJECTS / size
            (root / "toolscout.toml").write_text(text)
            rows = []
            async with Client(stdio(root), timeout=120) as client:
                definitions = await meta_tools(client)
                for q in targets:
                    rows.append({**await through_scout(client, definitions, q["query"]), "answer": q["answer"]})
            raw[f"scout {label} {size}"] = rows
            data[f"ToolScout {label}, {size} tools"] = agent_summary(rows)
            print(size, label, data[f"ToolScout {label}, {size} tools"], flush=True)
            (root / "toolscout.toml").write_text('embeddings = "openai"\n')
    save("agent_rows", raw)
    save("agent", data)


if __name__ == "__main__":
    asyncio.run({"mcp": mcp, "tokens": tokens, "agent": agent}[sys.argv[1]]())
