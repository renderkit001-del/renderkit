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

from .transitions import ALL_TYPES, TRANSITION_TYPES

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
IMAGE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
VOICE_RE = re.compile(r"^[a-z]{2}_[a-z0-9_]{2,32}$")

# Every voice shipped in kokoro-v1.0 (the model the engine downloads). A name
# that merely looks right used to pass validation and then kill the render in
# the prepare stage, so the list is checked up front instead.
KOKORO_VOICES: tuple[str, ...] = (
    "af_alloy", "af_aoede", "af_bella", "af_heart", "af_jessica", "af_kore", "af_nicole",
    "af_nova", "af_river", "af_sarah", "af_sky",
    "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx",
    "am_puck", "am_santa",
    "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
    "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
    "ef_dora", "em_alex", "em_santa",
    "ff_siwis",
    "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
    "if_sara", "im_nicola",
    "jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo",
    "pf_dora", "pm_alex", "pm_santa",
    "zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao", "zf_xiaoyi", "zm_yunjian", "zm_yunxi",
    "zm_yunxia", "zm_yunyang",
)
KOKORO_VOICE_PATTERN = "^(" + "|".join(KOKORO_VOICES) + ")$"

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

    ``url`` (direct image URL or local path) is the only real image source:
    AI image generation was removed in v6. A ``prompt`` without a ``url``
    renders the deterministic designed fallback (procedural gradient, no
    model, no API key) so a render is never blocked.
    """

    name: str = Field(..., description="Name used as {{img:name}} in scene HTML/CSS/JS")
    prompt: str = Field(default="", description="Optional description; a prompt without url renders the designed fallback")
    url: str = Field(default="", description="Direct image URL or local path (the real image source)")
    width: int | None = Field(default=None, ge=64, le=3840)
    height: int | None = Field(default=None, ge=64, le=3840)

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


GRAPHIC_KINDS = ("instagram_carousel", "instagram_single", "youtube_thumbnail", "youtube_banner", "logo")
GRAPHIC_SIZES = {
    "instagram_carousel": (1080, 1350),
    "instagram_single": (1080, 1350),
    "youtube_thumbnail": (1280, 720),
    "youtube_banner": (2560, 1440),
    "logo": (1080, 1080),
}


class GraphicFrame(StrictModel):
    """One rendered frame/slide. Every visual is the agent's own HTML/CSS/JS."""

    id: str
    html: str = ""
    css: str = ""
    js: str = ""
    images: list[ImageRef] = Field(default_factory=list, max_length=16)
    capture_time: float = Field(default=0.4, ge=0.0, le=30.0, description="Scene-local time to capture")
    background: str = Field(default="#000000", description="CSS background, or transparent")
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v) or len(v) > 64:
            raise ValueError("frame id: lowercase slug, max 64")
        return v


class GraphicRenderSettings(StrictModel):
    image_workers: int = Field(default=4, ge=1, le=8)
    screenshot_format: Literal["png", "jpeg"] = "png"
    jpeg_quality: int = Field(default=95, ge=60, le=100)


class GraphicProject(StrictModel):
    """A social graphic pack: carousel, single post, thumbnail, banner or logo."""

    id: str
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=12)
    kind: Literal["instagram_carousel", "instagram_single", "youtube_thumbnail", "youtube_banner", "logo"]
    width: int | None = Field(default=None, ge=256, le=3840)
    height: int | None = Field(default=None, ge=256, le=3840)
    transparent: bool | None = Field(default=None, description="Logo default: true")
    slides: list[GraphicFrame] = Field(..., min_length=1, max_length=20)
    assets: list[AssetRef] = Field(default_factory=list, max_length=40)
    data: dict[str, Any] = Field(default_factory=dict)
    render: GraphicRenderSettings = Field(default_factory=GraphicRenderSettings)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v) or len(v) > 64:
            raise ValueError("graphic id: lowercase slug, max 64")
        return v

    @field_validator("width", "height")
    @classmethod
    def _even(cls, v: int | None) -> int | None:
        if v is not None and v % 2:
            raise ValueError("width and height must be even")
        return v

    @model_validator(mode="after")
    def _defaults(self) -> "GraphicProject":
        if self.width is None or self.height is None:
            w, h = GRAPHIC_SIZES[self.kind]
            object.__setattr__(self, "width", self.width or w)
            object.__setattr__(self, "height", self.height or h)
        if self.transparent is None:
            object.__setattr__(self, "transparent", self.kind == "logo")
        max_slides = 20 if self.kind == "instagram_carousel" else (4 if self.kind == "logo" else 1)
        if len(self.slides) > max_slides:
            raise ValueError(f"{self.kind} allows at most {max_slides} slide(s)")
        ids = [s.id for s in self.slides]
        if len(ids) != len(set(ids)):
            raise ValueError("slide ids must be unique")
        asset_names = [a.name for a in self.assets]
        if len(asset_names) != len(set(asset_names)):
            raise ValueError("asset names must be unique")
        return self

    @property
    def orientation(self) -> str:
        return "vertical" if int(self.height or 0) > int(self.width or 0) else "horizontal"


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
    voice: str = Field(
        default="af_heart",
        description="Kokoro voice id, e.g. af_heart, am_michael, bf_emma",
        json_schema_extra={"pattern": KOKORO_VOICE_PATTERN},
    )
    speed: float = Field(default=1.0, ge=0.6, le=1.6)
    lang: str = Field(default="en-us")
    model_dir: str | None = Field(default=None, description="Directory with kokoro-v1.0.onnx and voices-v1.0.bin")

    @field_validator("voice")
    @classmethod
    def _voice(cls, v: str) -> str:
        if not VOICE_RE.match(v):
            raise ValueError("voice must look like af_heart / am_michael / bf_emma")
        if v not in KOKORO_VOICES:
            raise ValueError(
                f"unknown voice '{v}'. Pick one of: {', '.join(KOKORO_VOICES)}"
            )
        return v


class Music(StrictModel):
    """Optional background music mixed under narration (url or local path)."""

    source: str = Field(default="", min_length=1)
    volume: float = Field(default=0.12, ge=0.0, le=1.0)
    fade_in: float = Field(default=1.0, ge=0.0, le=30.0)
    fade_out: float = Field(default=2.0, ge=0.0, le=30.0)


class Transition(StrictModel):
    """A scene transition. v7 ships 40 cinematic built-ins plus ``custom``.

    ``type`` picks the built-in (see docs/TRANSITIONS.md for the full list
    with parameters): motion cuts (``slide`` ``push`` ``whip`` ``lift``
    ``roll`` ``swing`` ``shake`` ``tilt`` ``flip`` ``spin`` ``zoom`` ``dolly``
    ``drop`` ``rise``), wipes and masks (``wipe`` ``wipe-soft`` ``jam``
    ``doors`` ``blinds`` ``venetian`` ``iris`` ``diamond`` ``luma`` ``ripple``
    ``slice``), light and fx (``flash`` ``strobe`` ``burn`` ``leak``
    ``glitch`` ``rgb`` ``pixel`` ``grain`` ``morph``) and 3D turns
    (``cube`` ``door`` ``page`` ``card``) - plus the v5 primitives ``dip`` and
    ``fade``.

    ``auto`` is the zero-effort variety mode: the engine deterministically
    picks a different cinematic transition for every scene boundary, seeded
    from the project id. ``pool`` narrows the draw to the listed types.

    ``custom`` removes the last preset: the transition itself is authored
    from scratch. ``html`` is injected into the full-screen transition
    overlay, ``css`` styles it, and ``js`` may define
    ``window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl)`` which the
    engine calls every frame with the entrance/exit progress. Even without
    JS, the overlay's CSS can read the ``--rk-pin`` and ``--rk-pout`` custom
    properties the engine updates every frame, so a transition can be built
    with CSS alone. No preset look is imposed. ``custom`` is project-level
    only: per-scene transitions must use the built-ins or ``auto`` (a stage
    page can host only one ``__rkTransitionCustom`` hook).

    ``dir`` is the direction the motion moves toward on exit (left/right/
    up/down; in/out for axis-free types; ``auto`` = deterministic pick).
    ``ease``/``easeOut`` name RKFX easing curves for the entrance/exit.
    ``soft`` feathers wipe edges (0-1), ``amount`` scales light/glitch/shake
    intensity (0-1), ``color2`` is the secondary colour for two-tone
    transitions and ``leak``/``burn`` tints.
    """

    type: str = Field(
        default="dip",
        description="dip/fade/slide/zoom/wipe or any of the 40 v7 cinematic "
                    "built-ins, 'auto' for deterministic per-boundary variety, "
                    "or 'custom' (project-level only)",
        json_schema_extra={"enum": list(ALL_TYPES)},
    )
    duration: float = Field(default=0.6, ge=0.1, le=2.0)
    color: str = Field(default="#000000", description="Primary colour (dip base, wipe bar, door panels)")
    color2: str = Field(default="", description="Secondary/tint colour for leak, burn and two-tone looks")
    dir: str = Field(
        default="auto",
        description="Motion direction on exit: left/right/up/down, in/out, or auto (deterministic)",
    )
    ease: str = Field(default="", description="RKFX ease name for the entrance (default per type)")
    easeOut: str = Field(default="", description="RKFX ease name for the exit (default per type)")
    soft: float | None = Field(default=None, ge=0.0, le=1.0, description="Edge feather 0-1 (wipe-soft, luma)")
    amount: float | None = Field(default=None, ge=0.0, le=1.0, description="Intensity 0-1 (glitch, shake, flash, burn)")
    pool: list[str] = Field(
        default_factory=list, max_length=40,
        description="type=auto: restrict the automatic draw to these built-ins",
    )
    html: str = Field(default="", description="custom type: overlay HTML authored from scratch")
    css: str = Field(default="", description="custom type: overlay CSS (can use --rk-pin/--rk-pout)")
    js: str = Field(
        default="",
        description="custom type: optional JS defining window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl)",
    )

    @field_validator("type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        if v not in ALL_TYPES:
            raise ValueError(
                f"unknown transition type '{v}'. Built-ins: {', '.join(ALL_TYPES)}"
            )
        return v

    @field_validator("dir")
    @classmethod
    def _known_dir(cls, v: str) -> str:
        if v not in ("auto", "left", "right", "up", "down", "in", "out"):
            raise ValueError("dir must be auto, left, right, up, down, in or out")
        return v

    @field_validator("pool")
    @classmethod
    def _pool_types(cls, v: list[str]) -> list[str]:
        bad = [t for t in v if t not in TRANSITION_TYPES]
        if bad:
            raise ValueError(f"transition pool must list built-ins (no auto/custom): {bad}")
        return v

    @model_validator(mode="after")
    def _custom_needs_code(self) -> "Transition":
        if self.type == "custom" and not (self.html or self.css or self.js):
            raise ValueError("transition type 'custom' needs html, css or js authored from scratch")
        return self


class Sound(StrictModel):
    """The v7 auto sound-design layer.

    ``auto: true`` makes the engine add an AI sound design around the
    narration without the agent placing a single event: a whoosh into every
    scene boundary, an impact under the first frame and a riser under the
    closing seconds. Prompts are drawn deterministically from a curated
    variant library (seeded by the project id), so the same project always
    sounds the same, a 100-video batch varies boundary by boundary, and the
    per-variant WAVs are cached so a batch pays for each variant once.

    Manually placed ``sfx`` events win: an auto event is skipped when the
    agent already put an effect within 0.25s of the same moment.
    """

    auto: bool = Field(default=False, description="Generate whooshes/impacts/risers around the narration")
    whoosh: bool = Field(default=True, description="auto: a whoosh into every scene boundary")
    impact: bool = Field(default=True, description="auto: a soft impact under the opening frame")
    riser: bool = Field(default=True, description="auto: a riser under the closing seconds")
    volume: float = Field(default=0.6, ge=0.0, le=1.0, description="Base volume for auto events")
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1, description="Deterministic seed override")


class SfxEvent(StrictModel):
    """A sound effect placed on the final timeline.

    ``provider``: always ``stable-audio`` (Stable Audio 3 Small SFX, downloaded
    locally with no API key).
    """

    name: str = Field(..., description="Unique slug used for the cached WAV")
    prompt: str = Field(..., min_length=1, max_length=400)
    start: float = Field(default=0.0, ge=0.0, le=14400)
    duration: float = Field(default=2.0, gt=0.0, le=11.0)
    volume: float = Field(default=0.8, ge=0.0, le=1.0)
    provider: Literal["stable-audio"] = "stable-audio"
    steps: int = Field(default=8, ge=1, le=50)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not ID_RE.match(v) or len(v) > 64:
            raise ValueError("sfx name: lowercase slug, max 64")
        return v


class RenderSettings(StrictModel):
    """Engine knobs. Defaults render crisp 60fps video at 1920x1080."""

    max_chunk_seconds: float = Field(default=15.0, ge=5.0, le=300.0)
    max_chunks: int = Field(default=24, ge=1, le=64)
    image_workers: int = Field(default=4, ge=1, le=8)
    screenshot_format: Literal["png", "jpeg"] = "jpeg"
    jpeg_quality: int = Field(default=95, ge=60, le=100)
    encoder_preset: Literal["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"] = "veryfast"
    crf: int = Field(default=20, ge=15, le=30)
    maxrate_mbps: int = Field(default=10, ge=1, le=60)
    whisper_model: str = Field(default="base.en")
    sfx_provider: Literal["stable-audio"] = Field(default="stable-audio", description="AI SFX provider")
    sfx_model: str = Field(default="stable-audio-3-small-sfx", description="Stable Audio 3 Small SFX GGUF")
    sfx_steps: int = Field(default=8, ge=1, le=50)
    sfx_workers: int = Field(default=2, ge=1, le=4)
    chunk_workers: int | None = Field(
        default=None, ge=1, le=8,
        description="Parallel chunk renders on one machine. None (default) = "
                    "sequential, the byte-deterministic verified path. Set 2-8 "
                    "to trade byte-identical reruns for wall time: under heavy "
                    "CPU contention the compositor may rasterize a few pixels "
                    "differently (invisible, sub-pixel caption-blur noise). CI "
                    "renders chunks across isolated runners and is unaffected."
    )


class Scene(StrictModel):
    """One scene: free-form HTML/CSS/JS plus narration and images.

    ``duration`` is optional when narration exists: it becomes
    lead_in + narration audio + tail. It is required for silent scenes.
    """

    id: str
    narration: str = Field(default="", description="Spoken text. Empty = silent scene")
    duration: float | None = Field(default=None, gt=0, le=3600)
    lead_in: float = Field(default=0.15, ge=0.0, le=2.0)
    tail: float = Field(default=0.35, ge=0.0, le=5.0)
    audio: str = Field(default="", description="Pre-recorded narration (URL/path), overrides TTS")
    html: str = ""
    css: str = ""
    js: str = ""
    images: list[ImageRef] = Field(default_factory=list, max_length=64)
    background: str = Field(default="#000000")
    data: dict[str, Any] = Field(default_factory=dict)
    transition: Transition | None = Field(
        default=None,
        description="v7: per-scene transition (entrance of this scene, exit "
                    "of the previous one). Built-ins or 'auto' only - custom "
                    "is project-level. Overrides project.transition.",
    )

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
        if self.transition is not None and self.transition.type == "custom":
            raise ValueError(
                f"scene '{self.id}': transition type 'custom' is project-level only "
                "(one __rkTransitionCustom hook per stage page); use any of the 40 "
                "built-ins or 'auto' here and keep the custom look on project.transition"
            )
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
    transition: Transition | None = None
    sound: Sound | None = Field(
        default=None,
        description="v7 auto sound design: whooshes at scene boundaries, opening "
                    "impact and closing riser, generated like any other AI SFX",
    )
    # No event-count cap: stack/overlap as many AI sound effects as the
    # timeline needs. Each event is cached by prompt/duration/steps/seed, so a
    # big sound design only costs generation time once.
    sfx: list[SfxEvent] = Field(default_factory=list)
    assets: list[AssetRef] = Field(default_factory=list, max_length=200)
    scenes: list[Scene] = Field(..., min_length=1, max_length=500)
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
        sfx_names = [e.name for e in self.sfx]
        if len(sfx_names) != len(set(sfx_names)):
            raise ValueError("sfx names must be unique")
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



def load_graphic(source: str | Path | dict) -> GraphicProject:
    """Load a GraphicProject from a JSON file path, JSON string or dict."""
    if isinstance(source, GraphicProject):
        return source
    if isinstance(source, dict):
        return GraphicProject.model_validate(source)
    text = str(source)
    if text.lstrip().startswith("{"):
        return GraphicProject.model_validate_json(text)
    p = Path(text)
    if p.exists():
        return GraphicProject.model_validate_json(p.read_text(encoding="utf-8"))
    raise ValueError(f"graphic file not found: {source}")


def schema_bundle() -> dict[str, Any]:
    """JSON Schema for both spec types, keyed the way docs/schema stores it."""
    return {"project": Project.model_json_schema(), "graphic": GraphicProject.model_json_schema()}
