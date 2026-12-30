"""Video rendering engine: Wan2.2-TI2V-5B on OpenVINO, shot-by-shot, stitched with ffmpeg."""

from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import config
from .keepawake import keep_awake
from .script_schema import Script, Shot

log = logging.getLogger(__name__)

ProgressFn = Callable[[dict], None]


class RenderCancelled(RuntimeError):
    pass


def _segments_for(seconds: float, preset: config.Preset) -> list[int]:
    """Split a shot into segment frame counts. Later segments are conditioned on the previous last frame,
    so each one after the first contributes (frames - 1) new frames. All counts stay 4k+1."""
    total = max(5, (int(round(seconds * config.FPS)) // 4) * 4 + 1)
    segments: list[int] = []
    produced = 0
    while produced < total:
        needed = total - produced + (1 if segments else 0)
        n = min(preset.max_frames, needed)
        segments.append(n)
        produced += n - (1 if len(segments) > 1 else 0)
    return segments


def ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def write_video(frames: np.ndarray, path: Path, fps: int = config.FPS) -> None:
    """frames: (T, H, W, 3) uint8."""
    import imageio.v2 as imageio

    path.parent.mkdir(parents=True, exist_ok=True)
    writer = imageio.get_writer(
        str(path), fps=fps, codec="libx264", quality=None, pixelformat="yuv420p", output_params=["-crf", "18", "-preset", "medium"], macro_block_size=1
    )
    try:
        for f in frames:
            writer.append_data(f)
    finally:
        writer.close()


def concat_videos(parts: list[Path], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    list_file = out.with_suffix(".concat.txt")
    list_file.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in parts), encoding="utf-8")
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out)]
    subprocess.run(cmd, check=True)
    list_file.unlink(missing_ok=True)


class VideoEngine:
    """Owns the compiled OpenVINO pipeline. Thread-safe: one render at a time."""

    def __init__(self) -> None:
        self._pipe = None
        self._lock = threading.Lock()
        self._load_lock = threading.Lock()
        self.device_map = dict(config.DEVICE_MAP)
        self.model_dir = config.MODEL_DIR

    @property
    def loaded(self) -> bool:
        return self._pipe is not None

    def model_available(self) -> bool:
        from .ov_wan_helper import TRANSFORMER_PATH, TEXT_ENCODER_PATH, VAE_DECODER_FIRST_FRAME_PATH, VAE_DECODER_NEXT_FRAME_PATH, VAE_ENCODER_PATH

        return all((self.model_dir / p).exists() for p in (TRANSFORMER_PATH, TEXT_ENCODER_PATH, VAE_ENCODER_PATH, VAE_DECODER_FIRST_FRAME_PATH, VAE_DECODER_NEXT_FRAME_PATH))

    def load(self, progress: Optional[ProgressFn] = None) -> None:
        if self._pipe is not None:
            return
        with self._load_lock:
            if self._pipe is not None:
                return
            if not self.model_available():
                raise FileNotFoundError(
                    f"Converted model not found in {self.model_dir}. Run `python convert_model.py` first (see README)."
                )
            from .ov_wan_helper import OVWanImageToVideoPipeline

            t0 = time.time()
            if progress:
                progress({"stage": "loading_model", "message": f"Compiling Wan2.2 for {self.device_map} (first time can take several minutes)"})
            log.info("Loading %s on %s", self.model_dir, self.device_map)
            self._pipe = OVWanImageToVideoPipeline(self.model_dir, self.device_map, config.ov_config())
            log.info("Model ready in %.0fs", time.time() - t0)

    def unload(self) -> None:
        with self._lock:
            self._pipe = None

    def render_script(
        self,
        script: Script,
        preset: config.Preset,
        out_dir: Path,
        progress: Optional[ProgressFn] = None,
        cancel: Optional[threading.Event] = None,
        resume: bool = False,
    ) -> dict:
        progress = progress or (lambda _info: None)
        with self._lock, keep_awake():
            self.load(progress)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "script.json").write_text(script.model_dump_json(indent=2), encoding="utf-8")

            plan = [(shot, _segments_for(shot.duration_sec, preset)) for shot in script.shots]
            total_segments = sum(len(s) for _, s in plan)
            done_segments = 0
            shot_files: list[Path] = []
            t_start = time.time()

            for shot, segments in plan:
                if cancel and cancel.is_set():
                    raise RenderCancelled("cancelled")
                shot_path = out_dir / f"shot_{shot.id:02d}.mp4"
                if resume and shot_path.exists() and shot_path.stat().st_size > 0:
                    log.info("Resuming: shot %d already rendered (%s)", shot.id, shot_path.name)
                    shot_files.append(shot_path)
                    done_segments += len(segments)
                    progress({"stage": "shot_done", "shot": shot.id, "file": str(shot_path), "resumed": True, "segments_done": done_segments, "segments_total": total_segments})
                    continue
                shot_frames: list[np.ndarray] = []
                cond_image = None
                for seg_idx, n_frames in enumerate(segments):
                    if cancel and cancel.is_set():
                        raise RenderCancelled("cancelled")
                    info = {
                        "stage": "rendering",
                        "shot": shot.id,
                        "shots_total": len(plan),
                        "segment": seg_idx + 1,
                        "segments_in_shot": len(segments),
                        "segments_done": done_segments,
                        "segments_total": total_segments,
                    }

                    def step_progress(step: int, steps: int, _info=info) -> None:
                        progress({**_info, "step": step, "steps": steps, "elapsed_sec": round(time.time() - t_start)})

                    step_progress(0, preset.steps)
                    frames = self._render_segment(script, shot, preset, n_frames, cond_image, step_progress)
                    if cond_image is not None:
                        frames = frames[1:]  # first frame duplicates the conditioning frame
                    shot_frames.append(frames)
                    cond_image = frames[-1]
                    done_segments += 1

                shot_arr = np.concatenate(shot_frames, axis=0)
                write_video(shot_arr, shot_path)
                shot_files.append(shot_path)
                progress({"stage": "shot_done", "shot": shot.id, "file": str(shot_path), "frames": int(shot_arr.shape[0]), "segments_done": done_segments, "segments_total": total_segments})

            final = out_dir / f"{script.slug}.mp4"
            concat_videos(shot_files, final)
            result = {
                "video": str(final),
                "shots": [str(p) for p in shot_files],
                "duration_sec": round(sum(_frames_total(s) for _, s in plan) / config.FPS, 2),
                "preset": preset.name,
                "render_time_sec": round(time.time() - t_start),
            }
            (out_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            return result

    def _render_segment(self, script: Script, shot: Shot, preset: config.Preset, n_frames: int, cond_image, step_cb) -> np.ndarray:
        import torch
        from PIL import Image

        generator = torch.Generator().manual_seed(shot.seed) if shot.seed is not None else None
        image = Image.fromarray(cond_image) if cond_image is not None else None
        out = self._pipe(
            prompt=script.full_prompt(shot),
            image=image,
            negative_prompt=shot.negative_prompt or config.DEFAULT_NEGATIVE_PROMPT,
            height=preset.height,
            width=preset.width,
            num_frames=n_frames,
            num_inference_steps=preset.steps,
            guidance_scale=preset.guidance_scale,
            generator=generator,
            output_type="np",
            callback=step_cb,
        ).frames[0]
        return (np.clip(out, 0, 1) * 255).round().astype(np.uint8)


def _frames_total(segments: list[int]) -> int:
    return segments[0] + sum(n - 1 for n in segments[1:]) if segments else 0


_engine: Optional[VideoEngine] = None


def get_engine() -> VideoEngine:
    global _engine
    if _engine is None:
        _engine = VideoEngine()
    return _engine
