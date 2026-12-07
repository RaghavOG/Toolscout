"""Why does the agent miss? Split the saved runs, then replay some requests where it made no call."""

import asyncio
import json

from agent import SYSTEM, chat, meta_tools, stdio
from build import PROJECTS
from fastmcp import Client
from measure import QUERIES, RESULTS, save

REPLAY = 26


async def main() -> None:
    rows = json.loads((RESULTS / "agent_rows.json").read_text())
    data: dict = {"split": {}}
    for name, items in rows.items():
        called = [r for r in items if r["picked"]]
        right = sum(r["picked"] == r["answer"] for r in called)
        data["split"][name] = {"requests": len(items), "made_a_call": len(called),
                               "right_when_it_called_%": round(100 * right / len(called), 1)}

    missed = [r["answer"] for r in rows["scout vector 1000"] if not r["picked"]][:REPLAY]
    text = {q["answer"]: q["query"] for q in QUERIES}
    reasons = {"answered in words without calling": 0, "right tool was in its search results": 0,
               "call_tool failed": 0, "called this time": 0}
    examples = []
    (PROJECTS / "1000" / "toolscout.toml").write_text('embeddings = "openai"\n')
    async with Client(stdio(PROJECTS / "1000"), timeout=120) as client:
        definitions = await meta_tools(client)
        for answer in missed:
            messages = [{"role": "system", "content": SYSTEM + " Find it with search_tools first."},
                        {"role": "user", "content": text[answer]}]
            seen, called, failed, final = False, False, "", ""
            for _ in range(8):
                message = chat(messages, definitions)["choices"][0]["message"]
                messages.append(message)
                if not message.get("tool_calls"):
                    final = message.get("content") or ""
                    break
                for call in message["tool_calls"]:
                    result = await client.call_tool(call["function"]["name"],
                                                    json.loads(call["function"]["arguments"]), raise_on_error=False)
                    reply = result.content[0].text if result.content else "[]"
                    name = call["function"]["name"]
                    seen = seen or (name == "search_tools" and f'"{answer}"' in reply)
                    if name == "call_tool":
                        called = called or not result.is_error
                        failed = reply if result.is_error else failed
                    messages.append({"role": "tool", "tool_call_id": call["id"], "content": reply})
                if called:
                    break
            reasons["called this time"] += called
            reasons["right tool was in its search results"] += seen
            reasons["call_tool failed"] += bool(failed)
            reasons["answered in words without calling"] += bool(final) and not called
            if final and not called and len(examples) < 4:
                examples.append({"request": text[answer], "reply": final[:200]})
    data["replayed_no_call_requests"] = {"n": len(missed), **reasons, "examples": examples}
    save("why", data)


if __name__ == "__main__":
    asyncio.run(main())
