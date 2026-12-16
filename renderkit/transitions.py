"""The v7 transition library: 40 cinematic built-ins, per-scene transitions
and deterministic auto-variety.

v6 shipped five motion primitives (dip/fade/slide/zoom/wipe) plus the fully
agent-authored ``custom`` type. v7 multiplies the built-in surface so every
scene boundary can look different without the agent writing a line of
transition code:

- **40 built-in types** across four families (motion, wipes/masks, light/fx,
  3D). All are pure functions of the entrance/exit progress, so renders stay
  byte-deterministic.
- **Per-scene transitions** - ``scene.transition`` overrides
  ``project.transition`` for that scene's entrance (and the previous scene's
  exit), so a video can mix whooshes, glitches and page turns.
- **type ``auto``** - the engine picks a different cinematic transition for
  every boundary, deterministically seeded from the project id, so a batch of
  100 videos under one branding still varies boundary by boundary.

``custom`` stays project-level exactly as in v6: the agent's
``__rkTransitionCustom`` hook receives full (pin, pout) freedom and a per-scene
custom would create two conflicting hooks in one stage page. The spec rejects
``scene.transition.type == "custom"`` with a clear message instead.
"""
from __future__ import annotations

import hashlib
from typing import Any

# ---------------------------------------------------------------------------
# The registry. duration/ease defaults are per type; dir is the direction the
# motion moves TOWARD on exit (left = content slides out left, enters from the
# right). "auto" resolves deterministically per boundary.
# ---------------------------------------------------------------------------

TRANSITION_TYPES: tuple[str, ...] = (
    # v6 primitives (unchanged behaviour)
    "dip", "fade", "slide", "zoom", "wipe",
    # motion family
    "push", "whip", "lift", "roll", "swing", "shake", "tilt", "flip",
    "spin", "dolly", "drop", "rise",
    # wipes and masks
    "wipe-soft", "jam", "doors", "blinds", "venetian", "iris", "diamond",
    "luma", "ripple", "slice",
    # light and fx
    "flash", "strobe", "burn", "leak", "glitch", "rgb", "pixel", "grain",
    "morph",
    # 3d family
    "cube", "door", "page", "card",
)
CUSTOM_TYPE = "custom"
AUTO_TYPE = "auto"
ALL_TYPES: tuple[str, ...] = TRANSITION_TYPES + (AUTO_TYPE, CUSTOM_TYPE)

_DIRS = ("left", "right", "up", "down", "in", "out")

_DEFAULTS: dict[str, dict[str, Any]] = {
    "dip":   {"dir": "in",  "duration": 0.6, "ease": "inOutQuad", "easeOut": "inOutQuad"},
    "fade":  {"dir": "in",  "duration": 0.5, "ease": "outQuad",   "easeOut": "inQuad"},
    "slide": {"dir": "left", "duration": 0.45, "ease": "outCubic", "easeOut": "inQuad"},
    "zoom":  {"dir": "in",  "duration": 0.45, "ease": "outCubic",  "easeOut": "inQuad"},
    "wipe":  {"dir": "left", "duration": 0.5, "ease": "outQuad",  "easeOut": "inQuad"},
    "push":  {"dir": "left", "duration": 0.45, "ease": "outCubic", "easeOut": "inQuad"},
    "whip":  {"dir": "left", "duration": 0.35, "ease": "outExpo",  "easeOut": "inQuad"},
    "lift":  {"dir": "up",  "duration": 0.45, "ease": "outCubic",  "easeOut": "inQuad"},
    "roll":  {"dir": "left", "duration": 0.5, "ease": "outCubic",  "easeOut": "inQuad"},
    "swing": {"dir": "left", "duration": 0.6, "ease": "outBack",  "easeOut": "inQuad"},
    "shake": {"dir": "in",  "duration": 0.5, "ease": "outCubic",  "easeOut": "inQuad"},
    "tilt":  {"dir": "up",  "duration": 0.5, "ease": "outCubic",  "easeOut": "inQuad"},
    "flip":  {"dir": "left", "duration": 0.55, "ease": "outQuart", "easeOut": "inQuad"},
    "spin":  {"dir": "left", "duration": 0.6, "ease": "outCubic",  "easeOut": "inQuad"},
    "dolly": {"dir": "in",  "duration": 0.4, "ease": "outExpo",   "easeOut": "inQuad"},
    "drop":  {"dir": "down", "duration": 0.55, "ease": "outBounce", "easeOut": "inQuad"},
    "rise":  {"dir": "up",  "duration": 0.55, "ease": "outCubic",  "easeOut": "inQuad"},
    "wipe-soft": {"dir": "left", "duration": 0.55, "ease": "outQuad",  "easeOut": "inQuad"},
    "jam":   {"dir": "left", "duration": 0.5, "ease": "inOutQuad", "easeOut": "inOutQuad"},
    "doors": {"dir": "left", "duration": 0.55, "ease": "inOutQuad", "easeOut": "inOutQuad"},
    "blinds": {"dir": "left", "duration": 0.55, "ease": "outQuad",  "easeOut": "inQuad"},
    "venetian": {"dir": "up", "duration": 0.55, "ease": "outQuad", "easeOut": "inQuad"},
    "iris":  {"dir": "in",  "duration": 0.5, "ease": "inOutQuad", "easeOut": "inOutQuad"},
    "diamond": {"dir": "in", "duration": 0.5, "ease": "inOutQuad", "easeOut": "inOutQuad"},
    "luma":  {"dir": "in",  "duration": 0.5, "ease": "outQuad",   "easeOut": "inQuad"},
    "ripple": {"dir": "left", "duration": 0.6, "ease": "outQuad",  "easeOut": "inQuad"},
    "slice": {"dir": "left", "duration": 0.55, "ease": "outQuad",  "easeOut": "inQuad"},
    "flash": {"dir": "in",  "duration": 0.3, "ease": "outQuad",   "easeOut": "outQuad"},
    "strobe": {"dir": "in", "duration": 0.35, "ease": "linear",   "easeOut": "linear"},
    "burn":  {"dir": "in",  "duration": 0.6, "ease": "inOutQuad",  "easeOut": "inOutQuad"},
    "leak":  {"dir": "left", "duration": 0.7, "ease": "outSine",   "easeOut": "inSine"},
    "glitch": {"dir": "in", "duration": 0.45, "ease": "linear",   "easeOut": "linear"},
    "rgb":   {"dir": "in",  "duration": 0.4, "ease": "outQuad",   "easeOut": "inQuad"},
    "pixel": {"dir": "in",  "duration": 0.4, "ease": "outQuad",   "easeOut": "inQuad"},
    "grain": {"dir": "in",  "duration": 0.5, "ease": "inOutQuad", "easeOut": "inOutQuad"},
    "morph": {"dir": "in",  "duration": 0.45, "ease": "outCubic",  "easeOut": "inQuad"},
    "cube":  {"dir": "left", "duration": 0.55, "ease": "outCubic", "easeOut": "inQuad"},
    "door":  {"dir": "left", "duration": 0.6, "ease": "outCubic", "easeOut": "inQuad"},
    "page":  {"dir": "left", "duration": 0.6, "ease": "inOutQuad", "easeOut": "inOutQuad"},
    "card":  {"dir": "up",  "duration": 0.55, "ease": "outCubic",  "easeOut": "inQuad"},
}

# The curated pool type "auto" draws from: every cinematic type that reads
# well back-to-back. Hard cuts (dip/fade) and custom stay out of auto.
AUTO_POOL: tuple[str, ...] = (
    "slide", "push", "whip", "lift", "roll", "swing", "shake", "tilt", "flip",
    "spin", "zoom", "dolly", "drop", "rise",
    "wipe", "wipe-soft", "jam", "doors", "blinds", "venetian", "iris",
    "diamond", "luma", "ripple", "slice",
    "flash", "leak", "glitch", "rgb", "pixel", "morph",
    "cube", "door", "page", "card",
)


def _seed_int(text: str) -> int:
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:8], 16)


def _pick_dir(type_: str, seed_text: str) -> str:
    default = _DEFAULTS.get(type_, {}).get("dir", "left")
    if default in ("in", "out"):
        return default
    dirs = [d for d in _DIRS if d not in ("in", "out")]
    # Keep horizontal motion horizontal and vertical vertical so a "slide" never
    # tilts sideways: pick the sign, not the axis.
    axis = "x" if default in ("left", "right") else "y"
    axis_dirs = [d for d in dirs if (d in ("left", "right")) == (axis == "x")]
    sign = axis_dirs[(_seed_int(seed_text + type_) % len(axis_dirs))]
    return sign


def normalize_transition(tr: Any, project_id: str, scene_index: int) -> dict[str, Any]:
    """Resolve one Transition into the plain config dict the JS library reads.

    ``type: auto`` picks a concrete cinematic type deterministically from the
    project id + scene index, honouring ``pool`` when the agent narrowed it.
    Everything else passes through with per-type defaults filled in.
    """
    cfg_in = tr.model_dump(mode="json") if hasattr(tr, "model_dump") else dict(tr or {})
    type_ = str(cfg_in.get("type") or "dip")
    seed_text = f"{project_id}:{scene_index}"
    if type_ == AUTO_TYPE:
        pool = [t for t in (cfg_in.get("pool") or AUTO_POOL) if t in TRANSITION_TYPES]
        if not pool:
            pool = list(AUTO_POOL)
        type_ = pool[_seed_int(seed_text + "auto") % len(pool)]
    defaults = _DEFAULTS.get(type_, {})
    dir_ = str(cfg_in.get("dir") or "auto")
    if dir_ in ("", "auto"):
        dir_ = _pick_dir(type_, seed_text)
    return {
        "type": type_,
        "duration": float(cfg_in.get("duration") or defaults.get("duration", 0.5)),
        "color": str(cfg_in.get("color") or "#000000"),
        "color2": str(cfg_in.get("color2") or ""),
        "dir": dir_,
        "ease": str(cfg_in.get("ease") or defaults.get("ease", "outCubic")),
        "easeOut": str(cfg_in.get("easeOut") or defaults.get("easeOut", "inQuad")),
        "soft": float(cfg_in.get("soft") if cfg_in.get("soft") is not None else 0.5),
        "amount": float(cfg_in.get("amount") if cfg_in.get("amount") is not None else 0.5),
    }


def resolve_scene_transitions(project: Any) -> list[dict[str, dict[str, Any]]]:
    """Per-scene (entrance, exit) transition configs.

    Semantics (backwards compatible with v6):

    - scene i's ENTRANCE uses ``scenes[i].transition`` when set, else
      ``project.transition``, else no transition.
    - scene i's EXIT uses the ENTRANCE config of scene i+1 (the incoming
      scene's transition is what carries the viewer across the boundary);
      the last scene exits with its own entrance config so the video still
      lands on the intended look.

    When no per-scene overrides exist, next scene's transition == the project
    transition, so every boundary behaves exactly like v6.
    """
    scenes = list(getattr(project, "scenes", []) or [])
    project_tr = getattr(project, "transition", None)
    out: list[dict[str, dict[str, Any]]] = []
    for i in range(len(scenes)):
        scene_tr = getattr(scenes[i], "transition", None)
        cfg_in_tr = scene_tr if scene_tr is not None else project_tr
        cfg_in = normalize_transition(cfg_in_tr, project.id, i) if cfg_in_tr else None
        if i + 1 < len(scenes):
            next_tr = getattr(scenes[i + 1], "transition", None) or project_tr
            cfg_out = normalize_transition(next_tr, project.id, i + 1) if next_tr else None
        else:
            cfg_out = cfg_in
        out.append({"in": cfg_in, "out": cfg_out})
    return out


def transitions_summary(project: Any) -> dict[str, Any]:
    """What actually got resolved, for meta.json and CI verification."""
    resolved = resolve_scene_transitions(project)
    types = [r["in"]["type"] if r["in"] else "none" for r in resolved]
    per_scene = bool(getattr(project, "scenes", None) and any(
        getattr(s, "transition", None) is not None for s in project.scenes
    ))
    auto_used = bool(
        project.transition and project.transition.type == AUTO_TYPE
    ) or any(
        getattr(s, "transition", None) and getattr(s, "transition").type == AUTO_TYPE
        for s in getattr(project, "scenes", []) or []
    )
    return {
        "mode": ("per-scene" if per_scene else "project"),
        "auto": auto_used,
        "entrance_types": types,
        "library_size": len(TRANSITION_TYPES),
    }
