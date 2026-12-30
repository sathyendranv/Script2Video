"""Central configuration. Every value can be overridden with an environment variable."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

MODEL_ID = os.environ.get("S2V_MODEL_ID", "Wan-AI/Wan2.2-TI2V-5B-Diffusers")
MODEL_PRECISION = os.environ.get("S2V_MODEL_PRECISION", "INT4").upper()  # FP16 | INT8 | INT4


def _default_models_dir() -> Path:
    # setup.ps1 / setup.sh record the chosen location in .models_dir (kept out of cloud-synced folders).
    marker = PROJECT_ROOT / ".models_dir"
    if marker.exists():
        value = marker.read_text(encoding="utf-8").strip()
        if value:
            return Path(value)
    return PROJECT_ROOT / "models"


MODELS_DIR = Path(os.environ.get("S2V_MODELS_DIR") or _default_models_dir())
MODEL_DIR = MODELS_DIR / MODEL_ID.split("/")[-1] / MODEL_PRECISION
CACHE_DIR = Path(os.environ.get("S2V_CACHE_DIR", MODELS_DIR / "ov_cache"))
OUTPUT_DIR = Path(os.environ.get("S2V_OUTPUT_DIR", PROJECT_ROOT / "output"))

# OpenVINO device for each pipeline stage. GPU = Intel Arc / Xe iGPU.
DEVICE = os.environ.get("S2V_DEVICE", "GPU")
DEVICE_MAP = {
    "transformer": os.environ.get("S2V_DEVICE_TRANSFORMER", DEVICE),
    "text_encoder": os.environ.get("S2V_DEVICE_TEXT_ENCODER", DEVICE),
    "vae_encoder": os.environ.get("S2V_DEVICE_VAE", DEVICE),
    "vae_decoder": os.environ.get("S2V_DEVICE_VAE", DEVICE),
}

SERVICE_HOST = os.environ.get("S2V_HOST", "127.0.0.1")
SERVICE_PORT = int(os.environ.get("S2V_PORT", "8008"))

FPS = 24

DEFAULT_NEGATIVE_PROMPT = (
    "Bright tones, overexposed, static, blurred details, subtitles, style, works, paintings, images, "
    "static, overall gray, worst quality, low quality, JPEG compression residue, ugly, incomplete, "
    "extra fingers, poorly drawn hands, poorly drawn faces, deformed, disfigured, misshapen limbs, "
    "fused fingers, still picture, messy background, three legs, many people in the background, "
    "walking backwards, cartoon, anime, illustration, cgi, 3d render"
)


@dataclass(frozen=True)
class Preset:
    name: str
    width: int
    height: int
    max_frames: int  # per generated segment, must be 4k+1
    steps: int
    guidance_scale: float
    sec_per_step: float  # measured on Intel Arc B390 iGPU (Core Ultra X7 368H), CFG included
    description: str

    @property
    def max_segment_seconds(self) -> float:
        return (self.max_frames - 1) / FPS


# Width/height must be multiples of 32 (VAE 16x spatial * 2x patch).
# sec_per_step for "hd" is extrapolated from the two measured presets.
PRESETS: dict[str, Preset] = {
    "preview": Preset("preview", 832, 480, 33, 8, 4.0, 9.0, "832x480, ~1.3 s segments, 8 steps. Fast look-dev (~1.5 min per segment)."),
    "standard": Preset("standard", 832, 480, 81, 20, 5.0, 13.5, "832x480, up to 3.3 s segments, 20 steps. Good balance (~5 min per segment)."),
    "hd": Preset("hd", 1280, 704, 121, 30, 5.0, 50.0, "1280x704 (720p), up to 5 s segments, 30 steps. Best realism, slowest (~25 min per segment)."),
}
DEFAULT_PRESET = os.environ.get("S2V_DEFAULT_PRESET", "standard")
SEGMENT_OVERHEAD_SEC = 20  # text encoding + VAE decode + encode per segment

MAX_SHOTS = int(os.environ.get("S2V_MAX_SHOTS", "24"))
MAX_SHOT_SECONDS = float(os.environ.get("S2V_MAX_SHOT_SECONDS", "20"))


def ov_config() -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cfg = {"CACHE_DIR": str(CACHE_DIR)}
    if DEVICE.upper().startswith("GPU"):
        cfg["INFERENCE_PRECISION_HINT"] = "f16"
    return cfg
