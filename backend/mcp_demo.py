"""Places a test order through the MCP server, like an AI app would.

Usage: python mcp_demo.py [server address]
"""
import sys

import anyio
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

SERVER = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


async def main() -> None:
    async with httpx2.AsyncClient(timeout=60) as http:
        reply = await http.post(f"{SERVER}/api/eval/token", json=PROFILE)
        reply.raise_for_status()
        http.headers["Authorization"] = f"Bearer {reply.json()['token']}"

        async with Client(streamable_http_client(f"{SERVER}/mcp", http_client=http)) as client:

            async def call(tool: str, **arguments):
                result = await client.call_tool(tool, arguments)
                if result.is_error:
                    sys.exit(f"{tool} failed: {result.content[0].text}")
                return result.structured_content

            tools = (await client.list_tools()).tools
            print(f"1. Connected. {len(tools)} tools: {', '.join(t.name for t in tools)}")

            peanut = await client.call_tool("add_to_cart", {"dish_id": "D0010"})
            blocked = peanut.is_error and "ALLERGEN_CONFLICT" in peanut.content[0].text
            print(f"2. Peanut dish blocked: {'yes' if blocked else 'NO, THIS IS A BUG'}")

            cart = await call("add_to_cart", dish_id="D0017")
            print(f"3. Added {cart['items'][0]['name']}. Total: Rs {cart['total']}")

            preview = await call("preview_order")
            print("4. Preview ready. Got a confirmation id.")

            placed = await call("place_order", confirmation_id=preview["confirmation_id"])
            print(f"5. Order: {placed['result']}")

            again = await call("place_order", confirmation_id=preview["confirmation_id"])
            print(f"6. Same id used again: {again['result']}")

            order = await call("track_order")
            print(f"7. Status: {order['status']}, {order['minutes_left']} minutes left")


anyio.run(main)