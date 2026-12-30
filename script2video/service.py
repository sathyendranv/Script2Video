"""MCP server (streamable HTTP) + small REST surface for the video engine.

AnythingLLM connects to http://127.0.0.1:8008/mcp and calls the tools below from agent mode.
Humans can open http://127.0.0.1:8008/ for status and http://127.0.0.1:8008/jobs/<id> for progress.
"""

from __future__ import annotations

import logging
import os
import platform
import subprocess
from pathlib import Path
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse

from . import __version__, config
from .engine import _segments_for, get_engine
from .jobs import get_manager
from .script_schema import SCRIPT_JSON_EXAMPLE, Script, parse_script

log = logging.getLogger("script2video")

mcp = MCPServer(
    "script2video",
    title="script2video",
    description="Shot-list script to realistic video on Intel GPU (Wan2.2 + OpenVINO)",
    instructions=(
        "Renders a shot-list script into a realistic video with the Wan2.2 model running on the local Intel GPU "
        "through OpenVINO. Rendering is slow (minutes per shot): call generate_video, tell the user the job id, "
        "then poll get_video_job when asked. Never block waiting for completion."
    ),
    version=__version__,
)


def _video_url(path: str | Path) -> str:
    rel = Path(path).resolve().relative_to(config.OUTPUT_DIR.resolve()).as_posix()
    return f"http://{config.SERVICE_HOST}:{config.SERVICE_PORT}/videos/{rel}"


def _public(job) -> dict:
    d = job.to_public()
    if job.result:
        d["result"] = {**job.result, "video_url": _video_url(job.result["video"])}
    if job.status == "queued":
        d["queue_position"] = get_manager().queue_position(job.id)
    return d


@mcp.tool()
def get_video_presets() -> dict:
    """List render quality presets (resolution, max segment length, denoising steps) and engine status."""
    engine = get_engine()
    return {
        "default_preset": config.DEFAULT_PRESET,
        "presets": {k: {"width": v.width, "height": v.height, "max_segment_sec": round(v.max_segment_seconds, 1), "steps": v.steps, "description": v.description} for k, v in config.PRESETS.items()},
        "fps": config.FPS,
        "model": config.MODEL_ID,
        "precision": config.MODEL_PRECISION,
        "device": config.DEVICE_MAP,
        "model_converted": engine.model_available(),
        "model_loaded": engine.loaded,
        "limits": {"max_shots": config.MAX_SHOTS, "max_shot_seconds": config.MAX_SHOT_SECONDS},
        "script_schema_example": SCRIPT_JSON_EXAMPLE,
    }


@mcp.tool()
def validate_script(script: Any) -> dict:
    """Validate a shot-list script without rendering. Accepts the script JSON object or the JSON text.
    Returns the normalised script and planned duration, or the validation error."""
    try:
        s = parse_script(script)
    except Exception as exc:  # noqa: BLE001
        return {"valid": False, "error": str(exc), "expected_example": SCRIPT_JSON_EXAMPLE}
    return {"valid": True, "script": s.model_dump(), "total_seconds": round(s.total_seconds, 1), "shots": len(s.shots)}


@mcp.tool()
def generate_video(script: Any, preset: Optional[str] = None, resume_dir: Optional[str] = None) -> dict:
    """Start rendering a video from a shot-list script. Returns immediately with a job_id.

    script: JSON object (or JSON text) with keys title, style, shots[]. Each shot has id, duration_sec and a
    detailed visual prompt (subject, action, camera move, lighting, setting). Optional negative_prompt, seed.
    preset: 'preview' (fast, low-res), 'standard' (832x480, default) or 'hd' (1280x704, slow, most realistic).
    resume_dir: output_dir of an earlier interrupted job; shots already rendered there are reused.
    """
    s: Script = parse_script(script)
    job = get_manager().submit(s, preset or config.DEFAULT_PRESET, Path(resume_dir) if resume_dir else None)
    est_min = _estimate_minutes(s, config.PRESETS[job.preset])
    return {
        **_public(job),
        "status_url": f"http://{config.SERVICE_HOST}:{config.SERVICE_PORT}/jobs/{job.id}",
        "estimated_minutes": est_min,
        "note": "Rendering runs in the background on the Intel GPU. Use get_video_job(job_id) to check progress.",
    }


@mcp.tool()
def get_video_job(job_id: str) -> dict:
    """Get status, progress and (when done) the output video path/URL of a render job."""
    job = get_manager().get(job_id)
    if not job:
        return {"error": f"Unknown job_id {job_id}"}
    return _public(job)


@mcp.tool()
def list_video_jobs() -> list[dict]:
    """List all render jobs (newest first) with their status."""
    return [_public(j) for j in get_manager().list()]


@mcp.tool()
def cancel_video_job(job_id: str) -> dict:
    """Cancel a queued or running render job."""
    ok = get_manager().cancel(job_id)
    return {"job_id": job_id, "cancelled": ok}


@mcp.tool()
def open_video(path: str) -> dict:
    """Open a rendered video file in the default player on this machine (local use only)."""
    p = Path(path)
    if not p.exists() or p.suffix.lower() != ".mp4" or config.OUTPUT_DIR.resolve() not in p.resolve().parents:
        return {"opened": False, "error": "Path must be an existing .mp4 inside the output directory"}
    try:
        if platform.system() == "Windows":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return {"opened": True}
    except Exception as exc:  # noqa: BLE001
        return {"opened": False, "error": str(exc)}


def _estimate_minutes(script: Script, preset: config.Preset) -> float:
    segments = sum(len(_segments_for(s.duration_sec, preset)) for s in script.shots)
    seconds = segments * (preset.steps * preset.sec_per_step + config.SEGMENT_OVERHEAD_SEC)
    return round(seconds / 60, 1)


# ---------- REST / browser routes ----------


@mcp.custom_route("/", methods=["GET"])
async def index(_: Request) -> HTMLResponse:
    jobs = get_manager().list()
    rows = "".join(
        f"<tr><td><a href='/jobs/{j.id}'>{j.id}</a></td><td>{j.script.title}</td><td>{j.preset}</td><td>{j.status}</td>"
        f"<td>{j.progress.get('stage','')} shot {j.progress.get('shot','-')}/{j.progress.get('shots_total','-')} step {j.progress.get('step','-')}/{j.progress.get('steps','-')}</td>"
        f"<td>{('<a href=' + _video_url(j.result['video']) + '>video</a>') if j.result else ''}</td></tr>"
        for j in jobs
    )
    engine = get_engine()
    return HTMLResponse(
        f"<h2>script2video</h2><p>Model: {config.MODEL_ID} ({config.MODEL_PRECISION}) on {config.DEVICE} &mdash; "
        f"converted: {engine.model_available()}, loaded: {engine.loaded}</p>"
        f"<p>MCP endpoint: <code>http://{config.SERVICE_HOST}:{config.SERVICE_PORT}/mcp</code></p>"
        f"<table border=1 cellpadding=4><tr><th>job</th><th>title</th><th>preset</th><th>status</th><th>progress</th><th>output</th></tr>{rows}</table>"
    )


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    engine = get_engine()
    return JSONResponse({"ok": True, "model_converted": engine.model_available(), "model_loaded": engine.loaded, "jobs": len(get_manager().list())})


@mcp.custom_route("/jobs", methods=["GET"])
async def jobs_route(_: Request) -> JSONResponse:
    return JSONResponse([_public(j) for j in get_manager().list()])


@mcp.custom_route("/jobs/{job_id}", methods=["GET"])
async def job_route(request: Request) -> JSONResponse:
    job = get_manager().get(request.path_params["job_id"])
    if not job:
        return JSONResponse({"error": "not found"}, status_code=404)
    return JSONResponse(_public(job))


@mcp.custom_route("/jobs", methods=["POST"])
async def submit_route(request: Request) -> JSONResponse:
    body = await request.json()
    try:
        return JSONResponse(generate_video(body.get("script", body), body.get("preset"), body.get("resume_dir")))
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=400)


@mcp.custom_route("/videos/{path:path}", methods=["GET"])
async def video_route(request: Request):
    target = (config.OUTPUT_DIR / request.path_params["path"]).resolve()
    if config.OUTPUT_DIR.resolve() not in target.parents or not target.is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(str(target), media_type="video/mp4")


def main() -> None:
    logging.basicConfig(level=os.environ.get("S2V_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    get_manager()
    engine = get_engine()
    log.info("Model dir: %s (converted=%s)", engine.model_dir, engine.model_available())
    if os.environ.get("S2V_PRELOAD", "1") == "1" and engine.model_available():
        import threading

        threading.Thread(target=engine.load, name="preload", daemon=True).start()
    log.info("MCP endpoint: http://%s:%s/mcp", config.SERVICE_HOST, config.SERVICE_PORT)
    mcp.run(transport="streamable-http", host=config.SERVICE_HOST, port=config.SERVICE_PORT)


if __name__ == "__main__":
    main()
