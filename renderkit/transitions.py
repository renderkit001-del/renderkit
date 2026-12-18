"""v8 transitions: every transition is code the AI agent authors.

v7 shipped a 40-type built-in library. v8 deletes it: prebuilt looks are a
creative ceiling, not a floor. What remains is the *contract*:

- ``duration`` - the agent controls the timing (seconds, clamped for safety)
- ``html`` / ``css`` - the transition's own overlay, authored from scratch
  and free to read the ``--rk-pin`` / ``--rk-pout`` progress variables
- ``js`` - the motion: define ``__rkTransitionCustom(pin, pout, sceneEl,
  overlayEl, ctx)`` and drive any DOM/style/canvas state per frame. The
  engine calls it every frame of the boundary with the exact phase
  progress; everything else (easing, shapes, stagger, colour) is the
  agent's own code.
- ``data`` - free-form params the hook can read via ``ctx.data``.

v9.5 SEAMLESS adds the two-scene composite: when the incoming scene's
transition js defines ``window.__rkBoundaryCustom(p, layerA, layerB, ov,
ctx)`` the scenes OVERLAP by ``duration`` frames and a boundary stage keeps
BOTH alive at once - the outgoing scene's last frames and the incoming
scene's first frames render simultaneously, and the agent's code composes
them (push, wipe, zoom-through, parallax, glitch, doors...). No dip plates,
no hard page cut, no empty mid-transition frames. Transitions without the
boundary hook keep the exact v8 per-scene overlay model.

Per-scene transitions are first-class: ``scene.transition`` overrides
``project.transition`` for that boundary, so every scene break can carry a
different authored transition. A project with **no** transition renders
with hard cuts - exactly what the agent asked for, nothing imposed. The
MCP ``renderkit_transition_guide`` tool ships complete worked transition
code the agent composes and mutates; the engine itself ships zero looks.
"""

from __future__ import annotations

from typing import Any

from .timeline import BOUNDARY_HOOK

MAX_DURATION = 2.0
DEFAULT_DURATION = 0.55

# v8 removed the v5-v7 built-in types. Keep the names here for one purpose:
# a helpful validation message when an old spec still uses them.
REMOVED_V7_TYPES: tuple[str, ...] = (
    "dip", "fade", "slide", "zoom", "wipe", "push", "whip", "lift", "roll",
    "swing", "shake", "tilt", "flip", "spin", "dolly", "drop", "rise",
    "wipe-soft", "jam", "doors", "blinds", "venetian", "iris", "diamond",
    "luma", "ripple", "slice", "flash", "strobe", "burn", "leak", "glitch",
    "rgb", "pixel", "grain", "morph", "cube", "door", "page", "card",
    "custom", "auto",
)


def normalize_transition(tr: Any) -> dict[str, Any]:
    """Resolve one Transition into the plain config the runtime reads.

    v8: the only knobs are duration/html/css/js/data. Passing a removed
    v7 ``type`` raises with a message that tells the agent what to do
    instead of failing cold.
    """
    cfg = tr.model_dump(mode="json") if hasattr(tr, "model_dump") else dict(tr or {})
    type_ = cfg.pop("type", None)
    if type_ not in (None, "", "code"):
        hint = (
            f"'{type_}' was removed in v8 together with all prebuilt transition looks. "
            "Author the transition as code: set transition.js to define "
            "window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx), "
            "optionally transition.html/css for the overlay, and keep duration for timing. "
            "The renderkit_transition_guide MCP tool ships complete worked examples."
        )
        if type_ in REMOVED_V7_TYPES:
            raise ValueError(hint)
        raise ValueError(f"unknown transition type '{type_}'. {hint}")
    duration = cfg.get("duration")
    try:
        duration = float(duration) if duration is not None else DEFAULT_DURATION
    except (TypeError, ValueError):
        duration = DEFAULT_DURATION
    duration = max(0.08, min(MAX_DURATION, duration))
    return {
        "duration": duration,
        "html": str(cfg.get("html") or ""),
        "css": str(cfg.get("css") or ""),
        "js": str(cfg.get("js") or ""),
        "data": cfg.get("data") or {},
    }


def resolve_scene_transitions(project: Any) -> list[dict[str, dict[str, Any] | None]]:
    """Per-scene (entrance, exit) transition configs.

    scene i's ENTRANCE uses ``scenes[i].transition`` when set, else
    ``project.transition``; scene i's EXIT uses the ENTRANCE config of
    scene i+1 (the incoming boundary's transition carries the viewer
    across). The last scene exits with its own entrance config.
    A scene with no transition on either side is a hard cut (None).
    """
    scenes = list(getattr(project, "scenes", []) or [])
    project_tr = getattr(project, "transition", None)
    out: list[dict[str, dict[str, Any] | None]] = []
    for i in range(len(scenes)):
        tr_in = getattr(scenes[i], "transition", None)
        tr_in = tr_in if tr_in is not None else project_tr
        cfg_in = normalize_transition(tr_in) if tr_in else None
        if i + 1 < len(scenes):
            tr_out = getattr(scenes[i + 1], "transition", None) or project_tr
            cfg_out = normalize_transition(tr_out) if tr_out else None
        else:
            cfg_out = cfg_in
        out.append({"in": cfg_in, "out": cfg_out})
    return out


def transitions_summary(project: Any) -> dict[str, Any]:
    """What actually got resolved, for meta.json and CI verification."""
    resolved = resolve_scene_transitions(project)
    authored = [bool(r["in"]) for r in resolved]
    per_scene = bool(getattr(project, "scenes", None) and any(
        getattr(s, "transition", None) is not None for s in project.scenes
    ))
    has_js = any(
        (r["in"] or {}).get("js") or (r["out"] or {}).get("js")
        for r in resolved
    )
    live = 0
    scenes = list(getattr(project, "scenes", []) or [])
    project_tr = getattr(project, "transition", None)
    for i in range(1, len(scenes)):
        tr = getattr(scenes[i], "transition", None) or project_tr
        if tr is not None and (tr.js or "") and BOUNDARY_HOOK in tr.js:
            live += 1
    return {
        "mode": ("per-scene" if per_scene else ("project" if getattr(project, "transition", None) else "none")),
        "authored_boundaries": sum(1 for a in authored if a),
        "scene_count": len(resolved),
        "authored_hooks": bool(has_js),
        "live_composites": live,  # v9.5: two-scene boundary composites
        "library_size": 0,  # v8: the engine ships zero prebuilt looks
    }


def resolve_boundary_spec(project: Any, to_index: int) -> dict[str, Any] | None:
    """The transition cfg driving the live boundary ENTERING ``to_index``.

    A boundary is live when the incoming scene's transition js declares the
    boundary hook. The returned cfg is the FULL normalized transition
    (duration/html/css/js/data) - the agent's code runs in the boundary
    stage with both scenes alive.
    """
    scenes = list(getattr(project, "scenes", []) or [])
    if to_index <= 0 or to_index >= len(scenes):
        return None
    tr = getattr(scenes[to_index], "transition", None)
    if tr is None:
        tr = getattr(project, "transition", None)
    if tr is None:
        return None
    if not (tr.js or "") or BOUNDARY_HOOK not in tr.js:
        return None
    return normalize_transition(tr)


def boundary_stage_id(from_id: str, to_id: str) -> str:
    """Deterministic stage directory name for a live boundary."""
    return f"__bnd_{from_id}__{to_id}"
