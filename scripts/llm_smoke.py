"""Test the OVMS chat endpoint with the screenwriter prompt. Usage: python scripts/llm_smoke.py [user request]"""

import json
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://localhost:8000/v3"
MODEL = "OpenVINO/Qwen2.5-7B-Instruct-int4-ov"
ROOT = Path(__file__).resolve().parent.parent
system_prompt = (ROOT / "prompts" / "screenwriter_system_prompt.md").read_text(encoding="utf-8")
user = " ".join(sys.argv[1:]) or "I want a 15 second realistic clip of a lone fisherman on a misty lake at sunrise. No questions, just write the script."

body = {
    "model": MODEL,
    "max_tokens": 900,
    "temperature": 0.7,
    "stream": False,
    "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
}
req = urllib.request.Request(f"{BASE}/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
t0 = time.time()
resp = json.loads(urllib.request.urlopen(req, timeout=600).read())
dt = time.time() - t0
content = resp["choices"][0]["message"]["content"]
usage = resp.get("usage", {})
print(content)
print("\n---")
print(f"prompt_tokens={usage.get('prompt_tokens')} completion_tokens={usage.get('completion_tokens')} time={dt:.1f}s "
      f"-> {usage.get('completion_tokens', 0) / dt:.1f} tok/s (incl. prefill)")

# Verify the script block parses with our schema
sys.path.insert(0, str(ROOT))
from script2video.script_schema import parse_script  # noqa: E402

s = parse_script(content)
print(f"parsed OK: '{s.title}', {len(s.shots)} shots, {s.total_seconds:.0f} s total")
