"""v8.1 motion audit: which scenes move, and who is moving them?

The motion release has two sides - the runtime (RKMotion injected into every
stage: camera, choreography, kinetic typography, particles, parallax and the
life floor) and this pure-Python audit that answers, for every scene:

- did the agent author a declarative ``scene.motion`` plan?
- does the scene's own ``js`` animate (rk.motion / RKFX motion math / CSS
  animations / the sentence-swap layer)?
- which motion families are in play (camera, elements, text, particles,
  parallax)?
- if nothing at all is authored: will the engine life floor keep the frame
  alive? (the answer is always yes unless the agent explicitly said
  ``life: "off"``)

The summary goes into meta.json (``motion`` key) so a render's motion design
is visible in CI, and the MCP lint uses the same detection so agents get
actionable "your scene would sit frozen" advice instead of a silent
cheap-looking render. Nothing here ever blocks a render.
"""
from __future__ import annotations

import re
from typing import Any

# Scene-js patterns that mean "this scene animates itself". rk.motion.* is the
# v8.1 layer; track/spring/noise/fbm are the RKFX motion primitives; @keyframes
# / animation: are CSS-keyframe motion (the virtual clock seeks them
# deterministically); data-rk-swap is the sentence-swap layer.
JS_MOTION_RE = re.compile(
    r"rk\.motion\.|__rkMotionDiag|rk\.track\(|rk\.spring\(|rk\.noise\(|"
    r"rk\.fbm\(|@keyframes|animation\s*:|data-rk-swap|requestAnimationFrame",
    re.IGNORECASE,
)

_LIFE_FLOOR = {"auto", "subtle", "normal", "rich"}


def scene_js_has_motion(js: str) -> bool:
    """Does this scene's own JS produce motion? (cheap heuristic, no parse)"""
    return bool(js) and bool(JS_MOTION_RE.search(js))


def motion_summary(project: Any) -> dict[str, Any]:
    """Per-scene motion audit for meta.json. Pure, never raises on content."""
    scenes = list(getattr(project, "scenes", []) or [])
    rows: list[dict[str, Any]] = []
    for s in scenes:
        plan = getattr(s, "motion", None)
        js_motion = scene_js_has_motion(getattr(s, "js", "") or "")
        plan_authored = bool(
            plan
            and (
                getattr(plan, "camera", None)
                or getattr(plan, "elements", None)
                or getattr(plan, "text", None)
                or getattr(plan, "particles", None)
                or getattr(plan, "parallax", None)
            )
        )
        authored = plan_authored or js_motion
        life = getattr(plan, "life", "auto") if plan else "auto"
        floor = (life in _LIFE_FLOOR) and (life != "auto" or not authored)
        rows.append(
            {
                "id": getattr(s, "id", "?"),
                "plan": plan_authored,
                "js_motion": js_motion,
                "authored": authored,
                "camera": bool(plan and getattr(plan, "camera", None)) or js_motion,
                "elements": len(getattr(plan, "elements", None) or []) if plan else 0,
                "text": len(getattr(plan, "text", None) or []) if plan else 0,
                "particles": len(getattr(plan, "particles", None) or []) if plan else 0,
                "parallax": len(getattr(plan, "parallax", None) or []) if plan else 0,
                "life": life,
                "floor": floor,
            }
        )
    authored = sum(1 for r in rows if r["authored"])
    return {
        "scenes": rows,
        "scene_count": len(rows),
        "authored_scenes": authored,
        "floor_scenes": sum(1 for r in rows if r["floor"]),
        "moving_scenes": sum(1 for r in rows if r["authored"] or r["floor"]),
        "camera_scenes": sum(1 for r in rows if r["camera"]),
        "kinetic_text_scenes": sum(1 for r in rows if r["text"]),
        "particles_scenes": sum(1 for r in rows if r["particles"]),
        "parallax_scenes": sum(1 for r in rows if r["parallax"]),
        "frozen_scenes": [r["id"] for r in rows if not (r["authored"] or r["floor"])],
        "library_size": 0,  # the engine ships motion TOOLS, zero motion LOOKS
    }
