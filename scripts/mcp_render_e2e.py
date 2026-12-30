"""Submit a real preview job over MCP and poll until it finishes. Usage: python scripts/mcp_render_e2e.py"""

import asyncio
import json
import sys
import time
import urllib.request

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = "http://127.0.0.1:8008/mcp"
SCRIPT = {
    "title": "MCP e2e",
    "shots": [
        {"id": 1, "duration_sec": 1.2, "prompt": "Close-up of a steaming cup of coffee on a wooden table by a rainy window, soft morning light, static camera, photorealistic", "seed": 3},
        {"id": 2, "duration_sec": 1.2, "prompt": "Slow pan across a misty pine forest at dawn, sun rays through fog, photorealistic, film grain", "seed": 4},
    ],
}


def text(r):
    return "\n".join(getattr(c, "text", "") for c in r.content)


async def main():
    async with streamable_http_client(URL) as streams:
        async with ClientSession(*streams) as s:
            await s.initialize()
            r = json.loads(text(await s.call_tool("generate_video", {"script": SCRIPT, "preset": "preview"})))
            print("submitted:", r["job_id"], r["status"], "est", r.get("estimated_minutes"), "min")
            t0 = time.time()
            while True:
                j = json.loads(text(await s.call_tool("get_video_job", {"job_id": r["job_id"]})))
                p = j.get("progress", {})
                print(f"  {int(time.time()-t0):4d}s {j['status']:8s} shot {p.get('shot','-')}/{p.get('shots_total','-')} step {p.get('step','-')}/{p.get('steps','-')}")
                if j["status"] in ("done", "failed", "cancelled"):
                    break
                await asyncio.sleep(10)
            print(json.dumps(j, indent=2)[:1500])
            if j["status"] == "done":
                url = j["result"]["video_url"]
                data = urllib.request.urlopen(urllib.request.Request(url), timeout=30).read()
                print("downloaded", url, len(data), "bytes")
            return 0 if j["status"] == "done" else 1


sys.exit(asyncio.run(main()))
