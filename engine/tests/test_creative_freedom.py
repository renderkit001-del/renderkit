"""v5 creative-freedom tests: unlimited SFX, bigger scene budgets, custom transitions."""
from pathlib import Path

import pytest


def _base(patch: dict | None = None) -> dict:
    project = {"id": "freedom", "title": "Freedom", "scenes": [{"id": "s1", "narration": "hello"}]}
    project.update(patch or {})
    return project


def test_sfx_has_no_event_count_cap():
    """Sound design is limited only by generation time, not by a preset cap."""
    from renderkit.spec import Project

    sfx = [{"name": f"hit-{i}", "prompt": "impact", "start": float(i)} for i in range(200)]
    p = Project.model_validate(_base({"sfx": sfx}))
    assert len(p.sfx) == 200


def test_scene_budget_is_500():
    from renderkit.spec import Project

    scenes = [{"id": f"scene-{i}", "narration": "x"} for i in range(500)]
    p = Project.model_validate(_base({"scenes": scenes}))
    assert len(p.scenes) == 500
    with pytest.raises(Exception):
        Project.model_validate(_base({"scenes": scenes + [{"id": "overflow", "narration": "x"}]}))


def test_scene_duration_up_to_one_hour():
    from renderkit.spec import Project

    p = Project.model_validate({"id": "hour", "title": "H", "scenes": [{"id": "hold", "duration": 3600.0}]})
    assert p.scenes[0].duration == 3600.0
    with pytest.raises(Exception):
        Project.model_validate({"id": "hour", "title": "H", "scenes": [{"id": "hold", "duration": 3601.0}]})


def test_asset_budget_is_200_and_images_64_per_scene():
    from renderkit.spec import Project

    assets = [{"name": f"file-{i}.js", "url": "https://example.com"} for i in range(200)]
    images = [{"name": f"img-{i}", "url": "https://example.com/i.png"} for i in range(64)]
    p = Project.model_validate(_base({"assets": assets, "scenes": [{"id": "s1", "narration": "x", "images": images}]}))
    assert len(p.assets) == 200
    assert len(p.scenes[0].images) == 64


def test_sfx_can_start_past_one_hour():
    from renderkit.spec import Project

    p = Project.model_validate(_base({"sfx": [{"name": "late", "prompt": "boom", "start": 12000.0}]}))
    assert p.sfx[0].start == 12000.0


# -- custom, from-scratch transitions ----------------------------------------


def test_authored_transition_accepts_html_css_js():
    from renderkit.spec import Project

    tr = {
        "duration": 0.5,
        "html": '<div class="shutter"></div>',
        "css": ".shutter{position:absolute;inset:0;background:#111}",
        "js": "window.__rkTransitionCustom = (pin, pout, scene, overlay) => {}",
    }
    p = Project.model_validate(_base({"transition": tr}))
    assert p.transition is not None
    assert p.transition.duration == 0.5 and p.transition.html.startswith("<div")


def test_custom_transition_css_only_via_progress_vars():
    from renderkit.spec import Project

    tr = {"css": ".wipe{transform:translateX(calc((1 - var(--rk-pin)) * -100%))}"}
    p = Project.model_validate(_base({"transition": tr}))
    assert p.transition is not None


def test_custom_transition_requires_from_scratch_code():
    from renderkit.spec import Project

    with pytest.raises(Exception):
        Project.model_validate(_base({"transition": {"duration": 0.5}}))  # no html/css/js


def test_custom_transition_assets_are_injected_into_the_stage(tmp_path: Path):
    from renderkit.browser import CLOCK_JS, build_stage
    from renderkit.spec import Project

    tr = {
        "duration": 0.5,
        "html": '<div class="shutter">{{title}}</div>',
        "css": ".shutter{position:absolute;inset:0;background:radial-gradient(circle,#123,#000)}",
        "js": "window.__rkTransitionCustom = (pin, pout) => {}",
    }
    p = Project.model_validate(_base({"id": "custom-tr", "title": "Curtain Call", "transition": tr}))
    stage = build_stage(p, p.scenes[0], {"duration": 2.0, "frames": 120, "start_frame": 0}, {}, tmp_path)
    html = stage.read_text(encoding="utf-8")
    assert '<div class="shutter">Curtain Call</div>' in html
    assert "radial-gradient(circle,#123,#000)" in html
    transition_js = (stage.parent / "transition.js").read_text(encoding="utf-8")
    assert "__rkTransitionCustom" in transition_js
    assert 'src="stages/s1/transition.js"' in html
    # the custom overlay container must be transparent: the agent's html/css is
    # the only thing added on top of the scene
    assert 'id="rk-transition" class="rk-transition" style="background:transparent">' in html
    # the runtime publishes progress to CSS and to the agent's hook
    assert "--rk-pin" in CLOCK_JS and "--rk-pout" in CLOCK_JS
    # v8: the hook name lives in the runtime; the "custom" TYPE is gone
    assert "__rkTransitionCustom" in CLOCK_JS
    assert "case 'dip':" not in CLOCK_JS, "no prebuilt looks may return"


def test_custom_transition_does_not_hide_the_scene(tmp_path: Path):
    """The custom overlay must not paint a full-screen colour over the video.

    Regression: the overlay container used to keep the dip background even in
    custom mode, which covered every scene frame behind an opaque layer.
    """
    from PIL import Image

    from renderkit.browser import build_stage
    from renderkit.render import render_full
    from renderkit.spec import Project

    tr = {
        "duration": 0.4,
        "html": "<div class='curtain'></div>",
        "css": ".curtain{position:absolute;inset:0;background:#22c55e;opacity:var(--rk-c,0)}",
        "js": "window.__rkTransitionCustom = (pin, pout) => {"
             "document.documentElement.style.setProperty('--rk-c', Math.max(1-pin,pout).toFixed(4));};",
    }
    project = {
        "id": "custom-visibility",
        "title": "V",
        "width": 320,
        "height": 256,
        "fps": 30,
        "voice": {"provider": "none"},
        "captions": {"enabled": False},
        "transition": tr,
        "scenes": [
            {"id": "one", "duration": 1.0, "background": "#ffffff",
             "html": "<div class='t'>SCENE ONE</div>",
             "css": ".t{position:absolute;inset:0;display:grid;place-items:center;color:#000;font:700 34px system-ui}"},
        ],
    }
    p = Project.model_validate(project)
    stage = build_stage(p, p.scenes[0], {"duration": 1.0, "frames": 30, "start_frame": 0}, {}, tmp_path)
    assert 'style="background:transparent"' in stage.read_text(encoding="utf-8")

    out = tmp_path / "out"
    report = render_full(project, tmp_path / "bundle", out)
    import subprocess

    # frame 12 (pin=1, pout=0): the curtain is fully hidden mid-scene, the white
    # scene background must be plainly visible with nothing on top
    frame_clear = out / "clear.png"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", report["video"],
         "-vf", "select=eq(n\\,12)", "-vsync", "0", str(frame_clear)],
        check=True,
    )
    img = Image.open(frame_clear).convert("RGB")
    px = list(img.getdata())
    white = sum(1 for (r, g, b) in px if r > 230 and g > 230 and b > 230)
    assert white / len(px) > 0.9, f"scene hidden behind the overlay mid-scene (white={white / len(px):.2%})"

    # frame 20 (exit ramp, --rk-c = 0.25): the curtain must composite OVER the
    # white scene (pale wash ~ (200,240,215)), never over black
    frame_wash = out / "wash.png"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", report["video"],
         "-vf", "select=eq(n\\,20)", "-vsync", "0", str(frame_wash)],
        check=True,
    )
    wash = Image.open(frame_wash).convert("RGB")
    r, g, b = wash.getpixel((20, 20))  # far from the centred text
    assert r > 150 and g > 150 and b > 120, (
        f"curtain composited over black instead of the scene: (r,g,b)=({r},{g},{b})"
    )


def test_per_scene_transition_overrides_the_project_one_on_the_stage(tmp_path: Path):
    """v8: the stage carries THIS scene's authored transition, not the project's."""
    from renderkit.browser import build_stage
    from renderkit.spec import Project

    base = _base({
        "id": "per-scene-stage",
        "transition": {"duration": 0.4, "css": ".project{opacity:1}"},
        "scenes": [
            {"id": "s1", "duration": 1.0},
            {"id": "s2", "duration": 1.0,
             "transition": {"duration": 0.6, "html": "<div class='own'></div>",
                            "js": "window.__rkTransitionCustom = (p, o, el, ov, ctx) => {};"}},
        ],
    })
    p = Project.model_validate(base)
    assert len(p.scenes) == 2
    stage1 = build_stage(p, p.scenes[0], {"duration": 1.0, "frames": 60, "start_frame": 0}, {}, tmp_path)
    stage2 = build_stage(p, p.scenes[1], {"duration": 1.0, "frames": 60, "start_frame": 60}, {}, tmp_path)
    html1 = stage1.read_text(encoding="utf-8")
    html2 = stage2.read_text(encoding="utf-8")
    assert ".project{opacity:1}" in html1, "scene 1 inherits the project transition"
    assert "own" in html2 and ".project{opacity:1}" not in html2, "scene 2 carries its own transition"
    assert "ctx" in (stage2.parent / "transition.js").read_text(encoding="utf-8")


def test_no_transition_injects_nothing_and_hides_the_overlay(tmp_path: Path):
    from renderkit.browser import build_stage
    from renderkit.spec import Project

    p = Project.model_validate(_base())
    stage = build_stage(p, p.scenes[0], {"duration": 2.0, "frames": 120, "start_frame": 0}, {}, tmp_path)
    html = stage.read_text(encoding="utf-8")
    assert 'style="background:transparent">' in html, "the overlay stays transparent by design"
    assert (stage.parent / "transition.js").read_text(encoding="utf-8") == ""
