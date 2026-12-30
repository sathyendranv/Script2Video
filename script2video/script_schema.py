"""Script (shot list) schema shared by the LLM prompt, the MCP tool and the renderer."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from . import config


class Shot(BaseModel):
    id: int = Field(..., ge=1, description="1-based shot number, in playback order")
    duration_sec: float = Field(5.0, gt=0, le=config.MAX_SHOT_SECONDS, description="Shot length in seconds")
    prompt: str = Field(..., min_length=8, description="Detailed visual description of the shot (subject, action, camera, lighting)")
    negative_prompt: Optional[str] = Field(None, description="Things to avoid. Defaults to a realism-oriented negative prompt")
    seed: Optional[int] = Field(None, ge=0, description="Random seed for reproducibility")

    @field_validator("prompt")
    @classmethod
    def _strip(cls, v: str) -> str:
        return " ".join(v.split())


class Script(BaseModel):
    title: str = Field("untitled", description="Short title, used for the output file name")
    style: str = Field(
        "photorealistic, cinematic, natural lighting, shot on 35mm, shallow depth of field",
        description="Global look appended to every shot prompt",
    )
    shots: list[Shot] = Field(..., min_length=1, max_length=config.MAX_SHOTS)

    @model_validator(mode="after")
    def _ordered_ids(self) -> "Script":
        if len({shot.id for shot in self.shots}) != len(self.shots):
            raise ValueError("Shot IDs must be unique")
        self.shots.sort(key=lambda s: s.id)
        return self

    @property
    def total_seconds(self) -> float:
        return sum(s.duration_sec for s in self.shots)

    @property
    def slug(self) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", self.title.lower()).strip("-")
        return slug[:48] or "untitled"

    def full_prompt(self, shot: Shot) -> str:
        return f"{shot.prompt} {self.style}".strip()


_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def parse_script(payload: Any) -> Script:
    """Accept a dict, a JSON string, or chat text containing a fenced JSON block."""
    if isinstance(payload, Script):
        return payload
    if isinstance(payload, dict):
        return Script.model_validate(payload)
    if not isinstance(payload, str):
        raise ValueError(f"Unsupported script payload type: {type(payload).__name__}")
    text = payload.strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1)
    try:
        return Script.model_validate(json.loads(text))
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("No JSON object found in script text")
        return Script.model_validate(json.loads(text[start : end + 1]))


SCRIPT_JSON_EXAMPLE = {
    "title": "Morning in Kyoto",
    "style": "photorealistic, cinematic, soft morning light, shot on 35mm, shallow depth of field",
    "shots": [
        {
            "id": 1,
            "duration_sec": 5,
            "prompt": "Slow dolly shot along a narrow stone street in Kyoto at dawn, mist drifting between wooden "
            "machiya houses, a woman in a dark kimono walks away from camera carrying a paper umbrella",
        },
        {
            "id": 2,
            "duration_sec": 4,
            "prompt": "Close-up of steam rising from a ceramic cup of matcha on a wooden counter, sunlight "
            "streaking through a paper window, shallow focus, gentle handheld camera",
        },
    ],
}
