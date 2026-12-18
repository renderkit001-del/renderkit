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

# v8: transitions are agent-authored code; no type registry is imported.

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

# The 28 go_emotions labels the emotion layer scores and the AI BGM composes
# from. A mood that is not in this list used to pass validation and then
# silently render NEUTRAL music (the mood mapper's never-raise fallback),
# so a typo like 'exited' quietly ruined the audio - it fails up front now.
# Kept in lockstep with emotion/labels.py LABELS (test_v9 pins the equality).
EMOTION_LABELS: tuple[str, ...] = (
    "admiration", "amusement", "anger", "annoyance", "approval", "caring",
    "confusion", "curiosity", "desire", "disappointment", "disapproval",
    "disgust", "embarrassment", "excitement", "fear", "gratitude", "grief",
    "joy", "love", "nervousness", "optimism", "pride", "realization",
    "relief", "remorse", "sadness", "surprise", "neutral",
)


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


def _mood_validator(v: str) -> str:
    """Shared by Music and BgmTrack: pinning a mood must use a real label."""
    mood = str(v or "").strip()
    if mood and mood not in EMOTION_LABELS:
        raise ValueError(
            f"mood '{mood}' is not one of the 28 emotion labels "
            f"({', '.join(EMOTION_LABELS[:8])}, ...); leave it empty to follow "
            "the script's own emotion arc"
        )
    return mood


class Music(StrictModel):
    """Background music mixed under narration: a url, a local file - or AI.

    ``source: "ai"`` (v8) composes the track with the midi-model music
    model (keyless, deterministic): the emotion model scores the script,
    the mood arc picks tempo/key/instruments/drum kit, the model composes
    and the engine loops + fades the result to the exact video length.
    ``mood`` overrides the arc with one of the 28 emotion labels, ``seed``
    pins the composition (default: derived from the project id so the same
    project always renders the same track) and ``params`` gives the agent
    full manual control of the model conditioning (tempo, key, time_sig,
    instruments, drum_kit, temp, top_p, top_k, max_events).
    """

    source: str = Field(default="", min_length=1)
    volume: float = Field(default=0.12, ge=0.0, le=1.0)
    fade_in: float = Field(default=1.0, ge=0.0, le=30.0)
    fade_out: float = Field(default=2.0, ge=0.0, le=30.0)
    mood: str = Field(
        default="",
        description="source=ai: one of the 28 emotion labels; empty = follow the script's own emotion arc",
    )

    @field_validator("mood")
    @classmethod
    def _mood(cls, v: str) -> str:
        return _mood_validator(v)
    seed: int | None = Field(
        default=None, ge=0, le=2_147_483_647,
        description="source=ai: deterministic composition seed (default: project id hash)",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="source=ai: direct model conditioning overrides - tempo, key, time_sig, instruments, drum_kit, temp, top_p, top_k, max_events",
    )

    @property
    def is_ai(self) -> bool:
        return str(self.source).strip().lower() == "ai"


class BgmTrack(StrictModel):
    """One background-music track on the video timeline (v9 storytelling).

    A project can stack several BGM tracks and each one scores its own part
    of the story: ``bgm_tracks`` replaces the single ``music`` field when a
    video needs the music to CHANGE with the acts (calm opening, tense
    middle, triumphant end). Per track:

    - ``source`` - exactly like ``music.source``: ``"ai"`` composes with the
      midi-model, anything else is a URL/path to an audio file
    - ``start``/``end`` - seconds on the final timeline (end optional);
      alternatively list ``scenes`` and the engine derives the window from
      those scene boundaries automatically
    - ``crossfade`` - seconds of equal-power overlap with the neighbouring
      track at the boundary (default 1.5s)
    - ``mood``/``seed``/``params`` - the AI conditioning knobs, per track:
      pin ``mood`` for a deliberate act feel, or leave it empty to let the
      28-emotion model pick the DOMINANT feeling of the act's sentences

    Fail-soft like everything audio: a broken track is skipped, never fatal.
    """

    id: str
    source: str = Field(default="", min_length=1)
    start: float | None = Field(default=None, ge=0.0, le=14400.0)
    end: float | None = Field(default=None, gt=0.0, le=14400.0)
    scenes: list[str] = Field(default_factory=list, max_length=100)
    volume: float = Field(default=0.12, ge=0.0, le=1.0)
    fade_in: float = Field(default=1.0, ge=0.0, le=30.0)
    fade_out: float = Field(default=2.0, ge=0.0, le=30.0)
    crossfade: float = Field(default=1.5, ge=0.0, le=8.0)
    mood: str = Field(
        default="",
        description="source=ai: one of the 28 emotion labels for THIS act; empty = the act's own dominant sentence emotion",
    )

    @field_validator("mood")
    @classmethod
    def _mood(cls, v: str) -> str:
        return _mood_validator(v)

    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v) or len(v) > 64:
            raise ValueError("bgm track id: lowercase letters, digits and dashes (max 64)")
        return v

    @property
    def is_ai(self) -> bool:
        return str(self.source).strip().lower() == "ai"


class Transition(StrictModel):
    """A scene transition authored as code (v8: zero prebuilt looks).

    v8 deleted the 40 built-in types: a preset library is a creative
    ceiling. The transition IS the agent's code now:

    - ``duration`` - the agent controls the timing (seconds; the engine
      clamps it to half the scene on each side for safety)
    - ``html`` - overlay content, injected full-screen above the scene
    - ``css`` - overlay styles; may read the ``--rk-pin``/``--rk-pout``
      progress variables the engine updates every frame
    - ``js`` - the motion: define ``window.__rkTransitionCustom(pin, pout,
      sceneEl, overlayEl, ctx)``; the engine calls it on every frame of
      the boundary with exact phase progress and a rich ctx (rk helpers,
      the scene's emotion, the agent's own ``data``, a deterministic rng)

    Use it per scene (``scene.transition`` - every boundary can differ) or
    project-wide (``project.transition``). No transition set = a hard cut,
    by design. Passing a removed v7 ``type`` (slide, glitch, auto, custom,
    ...) fails with a message pointing at the authored path.
    """

    duration: float = Field(
        default=0.55, ge=0.08, le=2.0,
        description="Seconds of entrance/exit motion; the agent controls the timing",
    )
    html: str = Field(default="", description="Overlay HTML authored from scratch (injected above the scene)")
    css: str = Field(default="", description="Overlay CSS (can use --rk-pin/--rk-pout progress vars)")
    js: str = Field(
        default="",
        description="Motion hook: define window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx)"
        " - the engine calls it every boundary frame",
    )
    data: dict[str, Any] = Field(
        default_factory=dict,
        description="Free-form params the hook reads via ctx.data (colours, shapes, stagger counts, ...)",
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_prebuilt(cls, values: Any) -> Any:
        """v8 removed the prebuilt library - fail loudly with guidance."""
        if isinstance(values, dict):
            t = values.get("type")
            if isinstance(t, str) and t not in ("", "code"):
                raise ValueError(
                    f"transition type '{t}' was removed in v8 (prebuilt looks are a creative "
                    "ceiling). Author it as code: js defines "
                    "window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx), "
                    "html/css build the overlay, duration controls timing; drop the 'type' "
                    "field. The renderkit_transition_guide MCP tool ships complete worked examples."
                )
        return values

    @model_validator(mode="after")
    def _needs_code(self) -> "Transition":
        if not (self.html or self.css or self.js):
            raise ValueError(
                "transition needs html, css or js authored from scratch (v8 has no built-in looks); "
                "see renderkit_transition_guide()"
            )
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


class SceneMotion(StrictModel):
    """v8.1: the declarative motion plan - cinematic motion without a line
    of per-frame JS, for ANY agent.

    Every value is a parameter, never a look: the camera, choreography,
    kinetic typography, particles and parallax below are executed by the
    engine's motion runtime each frame (deterministic, exact 60fps).
    Scenes that animate via their own ``js`` skip the life floor automatically;
    ``life`` decides what happens when nothing is authored at all.

    life:  auto (default) = engine floor (slow camera drift + ambient dust)
                     only when the scene has no motion anywhere - once the
                     agent authors anything (plan or rk.motion calls) the
                     floor is gone and the agent owns every pixel.
        off/subtle/normal/rich = force the floor state explicitly.
    depth: auto (default, v9.5) = the engine's AMBIENT DEPTH floor - a
                     mood-reactive key-light bloom, parallax bokeh orbs,
                     top-light, edge vignette and film grain layered under
                     and over the scene so no frame reads flat. It follows
                     the 28-emotion layer (light follows the narration's
                     feelings) and the audio envelope (bloom pulses with
                     the voice). subtle/rich dial it down/up; off removes
                     it entirely - the agent always owns the frame.
    camera:    {dolly, zoom, rotate, drift, shake, ease, seed} - dolly accepts
               [x, y], {x, y}, a keyframe track [[t, [x, y]], ...] or
               {from, to, dur, ease}; zoom/rotate take value or track too.
               drift: {amp, speed, zoom} organic wander; shake: {amp, speed, rot}.
    elements:  [{select, enter: {from: {x, y, scale, rot, skew, opacity,
               blur}, dur, delay, stagger, order: linear|center|edges|random,
               ease|spring: {frequency, damping}}, exit: {to, at, dur, ease},
               idle: {bob|sway|wobble|breathe: {amp, speed}},
               react: {on: word|cue, prop: scale|y|rot|opacity, amp, frequency,
               damping}, origin, z}]
    text:      [{select, units: word|char, effect: rise|slide|flip|blur|scale|
               mask, from: {overrides}, dur, stagger, start, ease,
               idle: {wave: {amp, speed, phase}}}]
    particles: [{kind: dust|embers|snow|confetti|bokeh|sparks, count, hue,
               size, alpha, vel, drift, shape, blend, z, mount, seed}]
    parallax:  [{select, depth} - 0 pinned to the frame, 1 rides the camera,
               negative inverts]
    """

    life: Literal["auto", "off", "subtle", "normal", "rich"] = "auto"
    depth: Literal["auto", "off", "subtle", "normal", "rich"] = "auto"
    camera: dict[str, Any] | None = None
    elements: list[dict[str, Any]] = Field(default_factory=list)
    text: list[dict[str, Any]] = Field(default_factory=list)
    particles: list[dict[str, Any]] = Field(default_factory=list)
    parallax: list[dict[str, Any]] = Field(default_factory=list)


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
    motion: SceneMotion | None = Field(
        default=None,
        description="v8.1: declarative motion plan (camera/elements/text/"
                    "particles/parallax + life floor policy). Executed by the "
                    "engine each frame; scene js may use rk.motion on top.",
    )
    transition: Transition | None = Field(
        default=None,
        description="v8: per-scene authored transition code (html/css/js + "
                    "duration). Overrides project.transition for this "
                    "boundary; no prebuilt types exist anymore.",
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
        # v8: scene-level transitions ARE the authored kind - the v5-v7
        # "custom is project-level only" restriction is gone for good.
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
    # v9: multi-BGM storytelling. Mutually exclusive with `music` (a single
    # whole-video track); the linter and the engine both enforce that.
    bgm_tracks: list[BgmTrack] = Field(
        default_factory=list,
        max_length=12,
        description="v9: several BGM tracks, each scoring its own act of the story "
                    "(scenes or start/end windows, per-track mood/seed/params, crossfades)",
    )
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
        if self.music is not None and self.bgm_tracks:
            raise ValueError(
                "use either music (one whole-video track) or bgm_tracks (multi-act "
                "storytelling music), not both"
            )
        track_ids = [t.id for t in self.bgm_tracks]
        if len(track_ids) != len(set(track_ids)):
            raise ValueError("bgm track ids must be unique")
        known_scenes = set(ids)
        for i, t in enumerate(self.bgm_tracks):
            unknown = [s for s in t.scenes if s not in known_scenes]
            if unknown:
                raise ValueError(
                    f"bgm track '{t.id}' references unknown scene ids: {', '.join(unknown)}"
                )
            if t.start is not None and t.end is not None and t.end <= t.start:
                raise ValueError(f"bgm track '{t.id}': end must be greater than start")
            if t.start is None and not t.scenes and i == 0 and t.end is None:
                raise ValueError(
                    f"bgm track '{t.id}': needs scenes, start or end so the engine can "
                    "place it on the timeline"
                )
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
