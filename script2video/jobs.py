"""Background render jobs so MCP tool calls return immediately."""

from __future__ import annotations

import logging
import queue
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import config
from .engine import RenderCancelled, get_engine
from .script_schema import Script

log = logging.getLogger(__name__)


@dataclass
class Job:
    id: str
    script: Script
    preset: str
    out_dir: Path
    status: str = "queued"  # queued | running | done | failed | cancelled
    progress: dict = field(default_factory=dict)
    result: Optional[dict] = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    resume: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)

    def to_public(self) -> dict:
        d = {
            "job_id": self.id,
            "status": self.status,
            "title": self.script.title,
            "preset": self.preset,
            "shots": len(self.script.shots),
            "planned_duration_sec": round(self.script.total_seconds, 1),
            "progress": self.progress,
            "result": self.result,
            "error": self.error,
            "output_dir": str(self.out_dir),
            "queued_for_sec": round((self.started_at or time.time()) - self.created_at),
        }
        if self.started_at:
            d["running_for_sec"] = round((self.finished_at or time.time()) - self.started_at)
        return d


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._lock = threading.Lock()
        self._worker = threading.Thread(target=self._run, name="render-worker", daemon=True)
        self._worker.start()

    def submit(self, script: Script, preset: str, resume_dir: Optional[Path] = None) -> Job:
        if preset not in config.PRESETS:
            raise ValueError(f"Unknown preset '{preset}'. Choose from {list(config.PRESETS)}")
        job_id = uuid.uuid4().hex[:10]
        if resume_dir is not None:
            out_dir = Path(resume_dir)
            if config.OUTPUT_DIR.resolve() not in out_dir.resolve().parents or not out_dir.is_dir():
                raise ValueError("resume_dir must be an existing directory inside the output directory")
        else:
            out_dir = config.OUTPUT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_{script.slug}_{job_id}"
        job = Job(job_id, script, preset, out_dir, resume=resume_dir is not None)
        with self._lock:
            self._jobs[job_id] = job
        self._queue.put(job_id)
        log.info("Queued job %s (%s, %d shots, %s)", job_id, script.title, len(script.shots), preset)
        return job

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)

    def list(self) -> list[Job]:
        return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if not job or job.status in ("done", "failed", "cancelled"):
            return False
        job.cancel.set()
        if job.status == "queued":
            job.status = "cancelled"
            job.finished_at = time.time()
        return True

    def queue_position(self, job_id: str) -> int:
        ahead = [j for j in self._jobs.values() if j.status == "queued" and j.created_at < self._jobs[job_id].created_at]
        return len(ahead)

    def _run(self) -> None:
        engine = get_engine()
        while True:
            job_id = self._queue.get()
            job = self._jobs[job_id]
            if job.status == "cancelled":
                continue
            job.status = "running"
            job.started_at = time.time()
            try:
                job.result = engine.render_script(
                    job.script,
                    config.PRESETS[job.preset],
                    job.out_dir,
                    progress=lambda info, j=job: setattr(j, "progress", info),
                    cancel=job.cancel,
                    resume=job.resume,
                )
                job.status = "done"
                log.info("Job %s done -> %s", job_id, job.result["video"])
            except RenderCancelled:
                job.status = "cancelled"
            except Exception as exc:  # noqa: BLE001 - surface any failure to the caller
                job.status = "failed"
                job.error = f"{type(exc).__name__}: {exc}"
                log.error("Job %s failed:\n%s", job_id, traceback.format_exc())
            finally:
                job.finished_at = time.time()


_manager: Optional[JobManager] = None


def get_manager() -> JobManager:
    global _manager
    if _manager is None:
        _manager = JobManager()
    return _manager
