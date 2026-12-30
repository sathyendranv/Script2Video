"""Smoke test the running service over real MCP (streamable HTTP). Usage: python scripts/mcp_smoke.py [url]"""

import asyncio
import json
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

args = [a for a in sys.argv[1:] if not a.startswith("--")]
URL = args[0] if args else "http://127.0.0.1:8008/mcp"
SCRIPT = {"title": "Smoke", "shots": [{"id": 1, "duration_sec": 2, "prompt": "a quiet forest stream at dawn, slow dolly"}]}


def text(result):
    return "\n".join(getattr(c, "text", "") for c in result.content)


async def main():
    async with streamable_http_client(URL) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("tools:", [t.name for t in tools.tools])
            r = await session.call_tool("get_video_presets", {})
            print("presets:", text(r)[:400], "...")
            r = await session.call_tool("validate_script", {"script": SCRIPT})
            print("validate(dict):", text(r)[:200])
            r = await session.call_tool("validate_script", {"script": "```json\n" + json.dumps(SCRIPT) + "\n```"})
            print("validate(fenced):", text(r)[:120])
            r = await session.call_tool("validate_script", {"script": {"title": "bad", "shots": []}})
            print("validate(bad):", text(r)[:120])
            if "--submit" in sys.argv:
                r = await session.call_tool("generate_video", {"script": SCRIPT, "preset": "preview"})
                print("generate:", text(r)[:400])
                job = json.loads(text(r))["job_id"]
                await asyncio.sleep(2)
                r = await session.call_tool("get_video_job", {"job_id": job})
                print("job:", text(r)[:600])


asyncio.run(main())
