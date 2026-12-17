"""v8.1 unit tests: the motion-design layer.

Pins the contracts that must never drift:
- the runtime ships the motion API and the engine wires the tick
- the declarative scene.motion plan parses and reaches the stage payload
- the life floor policy (auto/off/subtle/normal/rich + graphics) is exact
- everything stays deterministic (no real-time sources inside the module)
- the MCP motion guide and the generated docs stay in sync

The browser-level behaviour (floor actually moving the camera, staggered
entrances, kinetic text, particles, word pulses, determinism under re-seek)
is proven by scripts/motion_smoke.py - six real-Chromium checks that run in
CI as the v8.1 motion proof.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from renderkit.spec import SceneMotion, load_project
from renderkit.motion import JS_MOTION_RE, motion_summary, scene_js_has_motion


def _base(patch: dict | None = None) -> dict:
    base = {
        "id": "v81",
        "title": "v8.1",
        "voice": {"provider": "none"},
        "scenes": [{"id": "s1", "duration": 1.0}],
    }
    if patch:
        base.update(patch)
    return base


# --------------------------------------------------------------------------
# the runtime contract: the motion kit ships and the engine drives it


def test_runtime_ships_rk_motion():
    from renderkit.browser import RKM_JS

    for needle in (
        "rk.motion",
        "__rkMotionTick",
        "__rkMotionDiag",
        "camWrap",
        "applyFloor",
        "planApply",
        "TEXT_EFFECTS",
        "P_KINDS",
        "orderRanks",
    ):
        assert needle in RKM_JS, needle
    # the register-and-forget api surface
    for api in ("cam:", "el:", "stagger:", "text:", "particles:", "parallax:", "plan:", "clear:", "noFloor:", "state:"):
        assert api in RKM_JS, api


def test_frame_driver_calls_the_motion_tick():
    from renderkit.browser import CLOCK_JS

    assert "window.__rkMotionTick" in CLOCK_JS, "the frame driver must tick the motion layer"
    # guarded call: stages without the module keep working
    assert "if (window.__rkMotionTick)" in CLOCK_JS


def test_init_script_injects_rk_motion_after_the_primitives():
    from renderkit.browser import _init_script

    p = load_project(_base())
    js = _init_script(p, p.scenes[0], {"frames": 60, "duration": 1.0, "start_frame": 0, "voice_offset": 0.0}, {})
    assert "rk.motion" in js, "RKM must be injected into every stage"
    assert js.index("window.rk =") < js.index("rk.motion"), "rk exists before the motion module runs"
    assert js.index("rk.noise") < js.index("rk.motion"), "RKFX primitives load before RKM uses them"


def test_scene_motion_plan_reaches_the_stage_payload():
    from renderkit.browser import _init_script

    p = load_project(_base({"scenes": [{
        "id": "s1", "duration": 1.0,
        "motion": {"life": "off", "camera": {"zoom": {"from": 1.2, "to": 1.0, "dur": 0.8}},
                   "text": [{"select": "h1", "effect": "flip"}]},
    }]}))
    js = _init_script(p, p.scenes[0], {"frames": 60, "duration": 1.0, "start_frame": 0, "voice_offset": 0.0}, {})
    assert '"motion"' in js, "the scene plan must ride the init payload"
    assert '"life": "off"' in js and '"effect": "flip"' in js


def test_graphic_flag_reaches_the_stage_payload():
    from renderkit.browser import _init_script

    p = load_project(_base())
    timing = {"frames": 60, "duration": 1.0, "start_frame": 0, "voice_offset": 0.0}
    js_video = _init_script(p, p.scenes[0], timing, {})
    assert '"graphic":false' in js_video.replace(" ", ""), "video stages default to graphic=false"
    js_graphic = _init_script(p, p.scenes[0], {**timing, "graphic": True}, {})
    assert '"graphic":true' in js_graphic.replace(" ", ""), "graphic captures must carry the flag"


def test_graphics_stage_timing_marks_graphic():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[2] / "renderkit" / "graphics.py").read_text(encoding="utf-8")
    assert '"graphic": True' in src, "the graphics render must flag its stage timing (no life floor on captures)"


# --------------------------------------------------------------------------
# determinism: the motion module may not touch real time or rng


def test_rk_motion_is_a_pure_function_of_time():
    from renderkit.browser import RKM_JS

    for banned in ("Math.random", "Date.now", "performance.now", "new Date"):
        assert banned not in RKM_JS, f"RKM must never use {banned}"
    # every randomness goes through the seeded rk.rng / noise
    assert "rk.rng(" in RKM_JS and "rk.noise(" in RKM_JS


def test_floor_camera_is_overscan_safe():
    from renderkit.browser import RKM_JS

    # the floor zoom track must settle at >= 1.03 so the ~8px drift can
    # never expose the stage edges
    assert "to: 1.035" in RKM_JS, "keep the life-floor overscan guarantee"
    assert "drift: { amp: 8" in RKM_JS or "drift: {amp: 8" in RKM_JS


# --------------------------------------------------------------------------
# the plan schema


def test_scene_motion_schema_accepts_full_plans():
    m = SceneMotion.model_validate({
        "life": "rich",
        "camera": {"dolly": [[0, [0, 0]], [3, [40, -10]]], "ease": "inOutSine", "shake": {"amp": 1.5}},
        "elements": [{"select": ".card", "enter": {"from": {"y": 80, "opacity": 0}, "stagger": 0.1, "order": "center"},
                      "react": {"on": "word", "prop": "scale", "amp": 0.06}}],
        "text": [{"select": "h1", "units": "char", "effect": "mask", "idle": {"wave": {"amp": 4}}}],
        "particles": [{"kind": "embers", "count": 30, "hue": [20, 45]}],
        "parallax": [{"select": ".bg", "depth": 0.4}],
    })
    assert m.life == "rich"
    assert m.camera["dolly"][1][1] == [40, -10]
    assert m.elements[0]["react"]["on"] == "word"


def test_scene_motion_rejects_bad_life():
    with pytest.raises(Exception):
        SceneMotion.model_validate({"life": "nope"})


def test_scene_motion_defaults_to_auto_and_empty():
    m = SceneMotion()
    assert m.life == "auto"
    assert m.camera is None and m.elements == [] and m.text == [] and m.particles == [] and m.parallax == []


# --------------------------------------------------------------------------
# the motion audit (meta.json "motion" + the MCP lint's source of truth)


def test_motion_summary_floor_policy():
    p = load_project(_base({"scenes": [
        {"id": "bare", "duration": 1.0},                      # nothing -> floor
        {"id": "plan", "duration": 1.0, "motion": {"camera": {"zoom": 1.05}}},  # authored -> no floor
        {"id": "js", "duration": 1.0, "js": "rk.motion.cam({});"},             # authored -> no floor
        {"id": "off", "duration": 1.0, "motion": {"life": "off"}},             # frozen on purpose
        {"id": "rich", "duration": 1.0, "motion": {"life": "rich"}},           # forced floor
    ]}))
    m = motion_summary(p)
    by = {r["id"]: r for r in m["scenes"]}
    assert by["bare"]["floor"] is True and by["bare"]["authored"] is False
    assert by["plan"]["floor"] is False and by["plan"]["authored"] is True
    assert by["js"]["floor"] is False and by["js"]["authored"] is True
    assert by["off"]["floor"] is False and by["off"]["authored"] is False
    assert by["rich"]["floor"] is True
    assert m["moving_scenes"] == 4
    assert m["frozen_scenes"] == ["off"]
    assert m["library_size"] == 0, "the engine ships motion tools, zero motion looks"


def test_motion_summary_detects_js_motion_kinds():
    assert scene_js_has_motion("rk.motion.el('.x', {});")
    assert scene_js_has_motion(".pulse{animation: pop .4s ease}@keyframes pop{to{transform:scale(1.1)}}")
    assert scene_js_has_motion("const s = rk.spring(rk.t, 0, 1);")
    assert scene_js_has_motion("<div data-rk-swap='zoom'></div>")
    assert not scene_js_has_motion("document.querySelector('#x').textContent = 'hi';")
    assert not scene_js_has_motion("")


def test_meta_carries_the_motion_block():
    from renderkit.motion import motion_summary

    p = load_project(_base())
    m = motion_summary(p)
    assert set(m) >= {"scenes", "authored_scenes", "floor_scenes", "moving_scenes", "frozen_scenes", "library_size"}


# --------------------------------------------------------------------------
# agent-facing surfaces stay in sync


def test_mcp_motion_guide_ships_full_contract():
    from renderkit.creative import motion_guide

    g = motion_guide()
    assert g["version"] == "8.1"
    for key in ("philosophy", "contract", "camera_params", "element_params", "text_params",
                "particles_params", "worked_examples", "recipes"):
        assert key in g, key
    assert "life_floor" in g["contract"]
    assert len(g["worked_examples"]) >= 6
    assert any("react" in json.dumps(v) for v in g["worked_examples"].values())


def test_generated_motion_guide_doc_is_fresh():
    root = Path(__file__).resolve().parents[2]
    from renderkit.creative import motion_guide

    rendered = json.dumps(motion_guide(), indent=2, ensure_ascii=False) + "\n"
    on_disk = (root / "docs" / "motion-guide.json").read_text(encoding="utf-8")
    assert on_disk == rendered, "run scripts/gen_catalog.py"


def test_creative_catalog_documents_motion():
    from renderkit.creative import creative_catalog

    c = creative_catalog()
    assert c["version"] == "8.1"
    assert "motion_design" in c
    assert "scene.motion" in c["motion_design"]["scene_plan"]


def test_mcp_server_registers_the_motion_guide_tool():
    import re

    from renderkit import mcp_server

    src = Path(mcp_server.__file__).read_text(encoding="utf-8")
    assert re.search(r"def renderkit_motion_guide\(\)", src)
    assert "renderkit_motion_guide" in src


def test_lint_advises_motion_for_frozen_scenes():
    """The lint's frozen-scene advice is what pushes agents to motion-design."""
    import re

    from renderkit import mcp_server

    src = Path(mcp_server.__file__).read_text(encoding="utf-8")
    assert "motion_summary" in src
    assert "renderkit_motion_guide ships worked plans" in src
    assert re.search(r"rk\\?\.motion", src), "beat-sync detection must know rk.motion"


# --------------------------------------------------------------------------
# the flagship examples are motion-designed (the standard for every video)


def test_boy_flagship_is_motion_designed():
    root = Path(__file__).resolve().parents[2]
    p = load_project(json.loads((root / "examples" / "boy-home-vs-gym.json").read_text()))
    m = motion_summary(p)
    assert m["scene_count"] == 4
    assert m["authored_scenes"] == 4, "every scene of the flagship must author motion"
    assert m["camera_scenes"] == 4, "every scene of the flagship must have a camera"
    assert m["kinetic_text_scenes"] == 4
    assert m["particles_scenes"] == 4
    assert m["floor_scenes"] == 0, "authored motion means no floor anywhere"


def test_motion_showcase_covers_the_disciplines():
    root = Path(__file__).resolve().parents[2]
    p = load_project(json.loads((root / "examples" / "motion-showcase.json").read_text()))
    m = motion_summary(p)
    assert m["authored_scenes"] == m["scene_count"] == 4
    assert m["camera_scenes"] == 4
    assert m["kinetic_text_scenes"] == 4
    assert m["particles_scenes"] == 4
    assert m["parallax_scenes"] >= 1, "the showcase must include depth parallax"
    assert m["frozen_scenes"] == []


def test_showcase_scene_js_parses():
    root = Path(__file__).resolve().parents[2]
    import os
    import tempfile

    d = json.loads((root / "examples" / "motion-showcase.json").read_text())
    for s in d["scenes"]:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(s["js"])
            path = f.name
        try:
            node = subprocess.run(["node", "--check", path], capture_output=True, text=True)
            assert node.returncode == 0, f"{s['id']}: {node.stderr[:200]}"
        finally:
            os.unlink(path)


# --------------------------------------------------------------------------
# the browser-level proof runs in CI (skipped when no chromium)


def test_motion_smoke_script_runs_green():
    root = Path(__file__).resolve().parents[2]
    script = root / "scripts" / "motion_smoke.py"
    assert script.exists(), "the v8.1 browser smoke must stay in the repo"
    try:
        import playwright  # noqa: F401
    except Exception:  # noqa: BLE001
        pytest.skip("playwright not installed")
    proc = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=600)
    if "ALL SMOKE: PASS" not in proc.stdout:
        pytest.fail(f"motion smoke failed:\n{proc.stdout[-800:]}\n{proc.stderr[-400:]}")


def test_clock_publishes_the_payload_for_late_layers():
    """v8.1 regression: RKMotion reads window.__RK_INIT, but the inlined
    payload only ever existed as a const inside the clock - every real render
    fell to the life floor while hand-built harnesses passed. The clock must
    publish INIT on window for any layer that loads after it."""
    from renderkit.browser import CLOCK_JS

    assert "window.__RK_INIT = INIT" in CLOCK_JS, (
        "the clock must export the payload or RKMotion only ever sees {} "
        "and every authored motion plan silently becomes the life floor"
    )


def test_real_stage_payload_path_applies_plans():
    """The plan must survive the exact _init_script string the renderer
    injects (not a hand-built harness): parse the produced script, confirm
    the inlined payload keeps the motion plan."""
    from renderkit.browser import _init_script

    p = load_project(_base({"scenes": [{
        "id": "s1", "duration": 1.0,
        "motion": {"life": "off", "particles": [{"kind": "sparks", "count": 5}],
                   "elements": [{"select": ".x", "enter": {"from": {"y": 20}}}]},
    }]}))
    js = _init_script(p, p.scenes[0], {"frames": 60, "duration": 1.0, "start_frame": 0, "voice_offset": 0.0}, {})
    # the inlined const INIT carries the plan AND the clock publishes it
    assert '"sparks"' in js and '"kind": "sparks"' in js.replace(" ", "").replace('"kind":"sparks"', '"kind": "sparks"') or '"sparks"' in js
    assert js.count('window.__RK_INIT') >= 2, "clock must publish INIT for late layers"
