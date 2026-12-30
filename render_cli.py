"""Render a script JSON file directly, without AnythingLLM / MCP.

    python render_cli.py examples/kyoto.json --preset preview
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from script2video import config  # noqa: E402
from script2video.engine import get_engine  # noqa: E402
from script2video.script_schema import parse_script  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("script", help="Path to a script JSON file, or '-' to read JSON from stdin")
    parser.add_argument("--preset", choices=list(config.PRESETS), default=config.DEFAULT_PRESET)
    parser.add_argument("--out", default=None, help="Output directory (default: ./output/<timestamp>_<title>)")
    parser.add_argument("--resume", action="store_true", help="Skip shots whose shot_XX.mp4 already exists in --out")
    args = parser.parse_args()
    if args.resume and not args.out:
        parser.error("--resume requires --out pointing at the previous output directory")

    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    text = sys.stdin.read() if args.script == "-" else Path(args.script).read_text(encoding="utf-8")
    script = parse_script(text)
    out_dir = Path(args.out) if args.out else config.OUTPUT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_{script.slug}"

    def progress(info: dict) -> None:
        if info.get("stage") == "rendering":
            print(f"\rshot {info['shot']}/{info['shots_total']} seg {info['segment']}/{info['segments_in_shot']} step {info['step']}/{info['steps']}  {info['elapsed_sec']}s", end="", flush=True)
        else:
            print("\n" + json.dumps(info))

    result = get_engine().render_script(script, config.PRESETS[args.preset], out_dir, progress=progress, resume=args.resume)
    print("\n" + json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
