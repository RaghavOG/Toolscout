"""Talk to the running app the way an agent would. Start the app first (see README).

Run: python try_it.py
"""

import asyncio
import os

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

URL = os.environ.get("STARTER_URL", "http://127.0.0.1:8000/mcp/")
ASHA, MEERA = "asha-demo-key-0000000000000001", "meera-demo-key-000000000000009"


async def ask(key: str, tool: str, arguments: dict):
    async with Client(StreamableHttpTransport(URL, auth=key)) as client:
        result = await client.call_tool(tool, arguments, raise_on_error=False)
        return result.content[0].text if result.is_error else result.data


async def main() -> None:
    print("Asha searches:", [m["id"] for m in await ask(ASHA, "search_tools", {"query": "where is my order"})])
    print("Asha's orders:", await ask(ASHA, "call_tool", {"tool_id": "tools.shop:my_orders", "arguments": {}}))
    print("Asha asks for Ravi's order:", await ask(ASHA, "call_tool",
                                                   {"tool_id": "tools.shop:get_order", "arguments": {"order_id": "1003"}}))
    print("Asha tries a refund:", await ask(ASHA, "call_tool",
                                            {"tool_id": "tools.shop:refund_order", "arguments": {"order_id": "1001"}}))
    print("Meera asks for a refund:", await ask(MEERA, "call_tool",
                                                {"tool_id": "tools.shop:refund_order", "arguments": {"order_id": "1003"}}))
    print("Meera tries to delete over HTTP:", await ask(MEERA, "call_tool",
                                                        {"tool_id": "tools.shop:delete_order", "arguments": {"order_id": "1"}}))


asyncio.run(main())
