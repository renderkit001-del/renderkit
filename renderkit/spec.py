"""Project schema: the creative contract an AI agent writes.

Everything in a RenderKit video is authored by the agent: scene HTML/CSS/JS,
image prompts, narration, caption styling. There are no templates and no
presets. RenderKit only supplies sane defaults so a minimal project renders.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
IMAGE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
VOICE_RE = re.compile(r"^[a-z]{2}_[a-z0-9_]{2,32}$")

DEFAULT_CAPTION_HTML = '<div class="rk-caption"><span class="rk-caption-text">{{text}}</span></div>'
DEFAULT_CAPTION_CSS = """#rk-caption-layer{position:absolute;inset:0;pointer-events:none}
.rk-caption{position:absolute;left:50%;bottom:5.5%;transform:translateX(-50%);max-width:82%;
padding:.32em .8em;border-radius:.32em;background:rgba(4,8,16,.66);color:#fff;
font:600 clamp(18px,3.1vw,54px)/1.24 "Inter","Segoe UI",system-ui,sans-serif;text-align:center;
letter-spacing:.01em;text-shadow:0 2px 14px rgba(0,0,0,.5)}
.rk-caption .rk-w{white-space:pre}
.rk-caption .rk-active{color:#67e8f9}
"""


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ImageRef(StrictModel):
    """An image used by a scene.

    Either ``prompt`` (generated with Cloudflare Workers AI) or ``url`` /
    local path (downloaded/copied). Optional width/height override the scene
    size; the engine clamps to model limits and saves a JPEG in the bundle.
    """

    name: str = Field(..., description="Name used as {{img:name}} in scene HTML/CSS/JS")
    prompt: str = Field(default="", description="Text-to-image prompt")
    url: str = Field(default="", description="Direct image URL or local path (skips generation)")
    width: int | None = Field(default=None, ge=64, le=2048)
    height: int | None = Field(default=None, ge=64, le=2048)
    model: str = Field(default="", description="Cloudflare model override (empty = project default)")
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not IMAGE_NAME_RE.match(v):
            raise ValueError("image name must be 1-64 chars of letters, digits, _ or -")
        return v

    @model_validator(mode="after")
    def _need_source(self) -> "ImageRef":
        if not self.prompt and not self.url:
            raise ValueError(f"image '{self.name}' needs a prompt or a url")
        return self


class AssetRef(StrictModel):
    """A file (font, JS framework, data) copied into the bundle.

    Reference it anywhere in scene HTML/CSS/JS as ``{{asset:name}}``; the
    engine rewrites the token to the bundle-relative file path.
    """

    name: str = Field(..., description="File name inside assets/files (letters, digits, _ - .)")
    url: str = Field(..., min_length=1, description="URL or local path")

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not re.match(r"^[A-Za-z0-9_.-]{1,80}$", v):
            raise ValueError("asset name: 1-80 chars of letters, digits, _ . -")
        if v in ("..", "."):
            raise ValueError("invalid asset name")
        return v


class Captions(StrictModel):
    """Caption track, burned into the frames from an HTML/CSS template.

    Word timestamps come from faster-whisper on the generated narration. Use
    ``{{text}}`` for a plain caption or ``{{words}}`` for karaoke-style word
    spans; the renderer marks the active word with the ``rk-active`` class.
    """

    enabled: bool = True
    max_words: int = Field(default=6, ge=1, le=20)
    max_chars: int = Field(default=42, ge=8, le=200)
    min_duration: float = Field(default=0.7, ge=0.2, le=5.0)
    gap: float = Field(default=0.04, ge=0.0, le=1.0)
    html: str = Field(default=DEFAULT_CAPTION_HTML, description="Caption HTML template")
    css: str = Field(default=DEFAULT_CAPTION_CSS, description="Caption CSS (full control)")
    language: str | None = Field(default=None, description="Whisper language hint, e.g. en, es, hi")
    model: str | None = Field(default=None, description="Whisper model override, e.g. small.en")
    js: str = Field(default="", description="Optional caption JS. Define window.__rkCaptionHook(markup, activeWord) for custom caption motion.")


class Voice(StrictModel):
    """Narration voice. provider=none renders silent scenes (duration required)."""

    provider: Literal["kokoro", "none"] = "kokoro"
    voice: str = Field(default="af_heart")
    speed: float = Field(default=1.0, ge=0.6, le=1.6)
    lang: str = Field(default="en-us")
    model_dir: str | None = Field(default=None, description="Directory with kokoro-v1.0.onnx and voices-v1.0.bin")

    @field_validator("voice")
    @classmethod
    def _voice(cls, v: str) -> str:
        if not VOICE_RE.match(v):
            raise ValueError("voice must look like af_heart / am_michael / bf_emma")
        return v


class Music(StrictModel):
    """Optional background music mixed under narration (url or local path)."""

    source: str = Field(default="", min_length=1)
    volume: float = Field(default=0.12, ge=0.0, le=1.0)
    fade_in: float = Field(default=1.0, ge=0.0, le=30.0)
    fade_out: float = Field(default=2.0, ge=0.0, le=30.0)


class RenderSettings(StrictModel):
    """Engine knobs. Defaults render crisp 60fps video at 1920x1080."""

    max_chunk_seconds: float = Field(default=25.0, ge=5.0, le=300.0)
    max_chunks: int = Field(default=12, ge=1, le=32)
    image_workers: int = Field(default=4, ge=1, le=8)
    screenshot_format: Literal["png", "jpeg"] = "png"
    jpeg_quality: int = Field(default=95, ge=60, le=100)
    encoder_preset: Literal["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"] = "medium"
    crf: int = Field(default=20, ge=15, le=30)
    maxrate_mbps: int = Field(default=10, ge=1, le=60)
    image_model: str = Field(default="auto", description="'auto' picks the fastest model that supports the size")
    image_providers: list[str] = Field(default_factory=lambda: ["lucid", "klein", "phoenix", "schnell"])
    whisper_model: str = Field(default="base.en")
    placeholder_on_image_error: bool = True


class Scene(StrictModel):
    """One scene: free-form HTML/CSS/JS plus narration and images.

    ``duration`` is optional when narration exists: it becomes
    lead_in + narration audio + tail. It is required for silent scenes.
    """

    id: str
    narration: str = Field(default="", description="Spoken text. Empty = silent scene")
    duration: float | None = Field(default=None, gt=0, le=1200)
    lead_in: float = Field(default=0.15, ge=0.0, le=2.0)
    tail: float = Field(default=0.35, ge=0.0, le=5.0)
    audio: str = Field(default="", description="Pre-recorded narration (URL/path), overrides TTS")
    html: str = ""
    css: str = ""
    js: str = ""
    images: list[ImageRef] = Field(default_factory=list, max_length=24)
    background: str = Field(default="#000000")
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v) or len(v) > 64:
            raise ValueError("scene id: lowercase letters, digits and dashes (max 64)")
        return v

    @model_validator(mode="after")
    def _unique_images(self) -> "Scene":
        names = [i.name for i in self.images]
        if len(names) != len(set(names)):
            raise ValueError(f"scene '{self.id}' has duplicate image names")
        return self


class Project(StrictModel):
    """A full video project. This is what MCP `render_video` receives."""

    id: str
    title: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=12)
    width: int = Field(default=1920, ge=256, le=3840)
    height: int = Field(default=1080, ge=256, le=3840)
    fps: int = Field(default=60)
    voice: Voice = Field(default_factory=Voice)
    captions: Captions = Field(default_factory=Captions)
    music: Music | None = None
    assets: list[AssetRef] = Field(default_factory=list, max_length=40)
    scenes: list[Scene] = Field(..., min_length=1, max_length=60)
    data: dict[str, Any] = Field(default_factory=dict)
    render: RenderSettings = Field(default_factory=RenderSettings)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v) or len(v) > 64:
            raise ValueError("project id: lowercase letters, digits and dashes (max 64)")
        return v

    @field_validator("width", "height")
    @classmethod
    def _even(cls, v: int) -> int:
        if v % 2:
            raise ValueError("width and height must be even numbers (H.264 requirement)")
        return v

    @field_validator("fps")
    @classmethod
    def _fps(cls, v: int) -> int:
        if v not in (24, 30, 60, 120):
            raise ValueError("fps must be 24, 30, 60 or 120 (60 is the RenderKit default)")
        return v

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        out = []
        for t in v:
            t = t.strip().lower()[:24]
            if t and t not in out:
                out.append(t)
        return out

    @model_validator(mode="after")
    def _scenes(self) -> "Project":
        ids = [s.id for s in self.scenes]
        if len(ids) != len(set(ids)):
            raise ValueError("scene ids must be unique")
        asset_names = [a.name for a in self.assets]
        if len(asset_names) != len(set(asset_names)):
            raise ValueError("asset names must be unique")
        for s in self.scenes:
            has_audio = bool(s.audio) or (s.narration and self.voice.provider == "kokoro")
            if s.duration is None and not has_audio:
                raise ValueError(
                    f"scene '{s.id}' has no audio: set duration or narration (or voice.provider=kokoro)"
                )
        return self

    @property
    def orientation(self) -> str:
        return "vertical" if self.height > self.width else "horizontal"

    def scene(self, scene_id: str) -> Scene:
        for s in self.scenes:
            if s.id == scene_id:
                return s
        raise KeyError(scene_id)


def load_project(source: str | Path | dict) -> Project:
    """Load from a JSON file path, JSON string or dict."""
    if isinstance(source, Project):
        return source
    if isinstance(source, dict):
        return Project.model_validate(source)
    text = str(source)
    if text.lstrip().startswith("{"):
        try:
            return Project.model_validate_json(text)
        except Exception as e:
            raise ValueError(f"could not parse project JSON: {e}") from e
    p = Path(text)
    if p.exists():
        return Project.model_validate_json(p.read_text(encoding="utf-8"))
    raise ValueError(f"project file not found: {source}")

