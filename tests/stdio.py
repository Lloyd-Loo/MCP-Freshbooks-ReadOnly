"""Verify the actual process handshake and tool list without reading any records."""
import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    launcher = Path(__file__).resolve().parents[1] / "launch.py"
    params = StdioServerParameters(command=sys.executable, args=["-I", "-B", str(launcher)],
                                   env={"ACTOR_STANDBY_PORT": "5555", "FASTMCP_HOST": "0.0.0.0"})
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert len(tools) == 27 and all(t.annotations.readOnlyHint for t in tools)
        bad = await client.call_tool("send_invoice", {"invoice_id": 1})
        assert bad.isError
        print("stdio OK, 27 read-only tools, send_invoice rejected")


asyncio.run(asyncio.wait_for(check(), 15))
