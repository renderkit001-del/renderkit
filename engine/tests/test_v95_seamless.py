"""v9.5 SEAMLESS regression tests: the overlap timeline, boundary composites
and the model-host contracts.

These pin the three architectural guarantees of the release:
1. A live boundary (the incoming scene's transition defines
   __rkBoundaryCustom) overlaps the scenes by clamped duration frames,
   narration keeps its sequential positions, and chunk coverage is exact.
2. A transition WITHOUT the boundary hook produces the exact v8 timeline
   (zero overlap, full sequential frames) - no regression for old specs.
3. The vendored model hosts (vendor/emotion, vendor/bgm) install and
   resolve the engine's import surface.
"""
import json
import sys
from pathlib import Path

import pytest

from renderkit.spec import Project, Scene, Transition, load_project
from renderkit.timeline import (
    BOUNDARY_HOOK,
    boundary_frames_for,
    compute_timeline,
    plan_chunks,
    scene_boundaries,
    total_frames,
)
from renderkit.transitions import (
    boundary_stage_id,
    resolve_boundary_spec,
    transitions_summary,
)

HOOK = "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{};"
REPO = Path(__file__).resolve().parents[2]


def _project(transition_js=None, durations=(2.0, 3.0, 2.0), fps=30):
    scenes = []
    for i, dur in enumerate(durations):
        tr = None
        if transition_js and i > 0:
            tr = Transition(duration=0.4, html="<div></div>", css="", js=transition_js)
        scenes.append(Scene(id=f"s{i+1}", narration="", duration=dur, transition=tr))
    return Project(id="t", title="T", fps=fps, width=540, height=960, scenes=scenes)


def test_boundary_hook_makes_scenes_overlap():
    p = _project(HOOK)
    t = compute_timeline(p)
    assert t[0].overlap_out > 0 and t[1].overlap_in == t[0].overlap_out
    assert t[1].start_frame < t[0].end_frame, "visual timelines must overlap"
    # narration never overlaps: sequential audio positions
    assert t[1].audio_start_frame == t[0].audio_start_frame + t[0].frames
    assert t[2].audio_start_frame == t[1].audio_start_frame + t[1].frames
    # total is the visual span, not the naive sum
    assert total_frames(t) == sum(x.frames for x in t) - t[0].overlap_out - t[1].overlap_out


def test_no_hook_is_the_exact_v8_timeline():
    p = _project("window.__rkTransitionCustom=(pin,pout,el,ov,ctx)=>{};")
    t = compute_timeline(p)
    assert all(x.overlap_in == 0 and x.overlap_out == 0 for x in t)
    assert [x.start_frame for x in t] == [0, 60, 150]
    assert total_frames(t) == 210


def test_boundary_frames_clamped_to_short_scenes():
    p = _project(HOOK, durations=(0.5, 0.5, 0.5), fps=30)
    t = compute_timeline(p)
    # a 0.5s scene (15 frames) clamps the boundary to a third: 5 frames
    assert t[0].overlap_out == min(12, 15 // 3, 15 // 3)
    assert total_frames(t) == 15 + 15 + 15 - t[0].overlap_out - t[1].overlap_out


def test_chunks_cover_exactly_and_reference_both_boundary_scenes():
    p = _project(HOOK)
    t = compute_timeline(p)
    b = scene_boundaries(p, t)
    assert [(x.from_id, x.to_id) for x in b] == [("s1", "s2"), ("s2", "s3")]
    for one_scene_per_chunk in (False, True):
        chunks = plan_chunks(t, p.fps, 1.0 if one_scene_per_chunk else 999, 8)
        assert sum(c.frames for c in chunks) == total_frames(t)
        prev_end = None
        for c in chunks:
            if prev_end is not None:
                assert c.start_frame == prev_end, "chunk coverage must be contiguous"
            prev_end = c.end_frame
            for u in c.units:
                if u["kind"] == "boundary":
                    assert u["from"] in c.needs_scenes and u["to"] in c.needs_scenes
        # every boundary unit exists exactly once across all chunks
        units = [u for c in chunks for u in c.units if u["kind"] == "boundary"]
        assert [u["frames"] for u in units] == [x.frames for x in b]


def test_boundary_spec_resolution():
    p = _project(HOOK)
    assert resolve_boundary_spec(p, 1) is not None
    assert resolve_boundary_spec(p, 0) is None
    assert resolve_boundary_spec(p, 9) is None
    v8 = _project("window.__rkTransitionCustom=(pin,pout,el,ov,ctx)=>{};")
    assert resolve_boundary_spec(v8, 1) is None
    assert BOUNDARY_HOOK in resolve_boundary_spec(p, 1)["js"]
    assert boundary_stage_id("s1", "s2") == "__bnd_s1__s2"


def test_summary_counts_live_composites():
    p = _project(HOOK)
    s = transitions_summary(p)
    assert s["live_composites"] == 2
    v8 = _project("window.__rkTransitionCustom=(pin,pout,el,ov,ctx)=>{};")
    assert transitions_summary(v8)["live_composites"] == 0


def test_boundary_frames_for_rejects_wrong_hook():
    p = _project(None)
    scenes = [Scene(id="a", duration=2.0), Scene(id="b", duration=2.0, transition=Transition(duration=0.6, html="", css="", js="console.log(1);"))]
    p2 = Project(id="x", title="X", fps=30, width=540, height=960, scenes=scenes)
    assert boundary_frames_for(p2.scenes[1], 30, 60, 60) == 0  # no hook -> not live


def test_boundary_smoke_spec_parses_and_overlaps():
    path = Path("/home/z/my-project/scripts/boundary-smoke.json")
    if not path.exists():
        pytest.skip("smoke spec not on this machine")
    p = load_project(path)
    t = compute_timeline(p)
    assert t[0].overlap_out == 15 and t[1].overlap_in == 15
    chunks = plan_chunks(t, p.fps, 3.0, 8)
    assert sum(c.frames for c in chunks) == total_frames(t)


def test_vendored_model_hosts_import():
    # the vendored hosts are installed as editable packages in CI; locally
    # they may also be importable straight from vendor/
    try:
        import emotion  # noqa: F401
        import bgm  # noqa: F401
        from bgm.pipeline import MOOD_BRIEFS  # noqa: F401
        from emotion.labels import mood  # noqa: F401
    except ImportError:
        vendored = REPO / "vendor"
        if not (vendored / "emotion").exists():
            pytest.skip("vendored hosts not installed and repo layout differs")
        for pkg in ("emotion", "bgm"):
            sys.path.insert(0, str(vendored / pkg))
        import emotion  # noqa: F401
        import bgm  # noqa: F401
    assert set(MOOD_BRIEFS) == {
        "admiration", "amusement", "anger", "annoyance", "approval", "caring",
        "confusion", "curiosity", "desire", "disappointment", "disapproval",
        "disgust", "embarrassment", "excitement", "fear", "gratitude",
        "grief", "joy", "love", "nervousness", "optimism", "pride",
        "realization", "relief", "remorse", "sadness", "surprise", "neutral",
    }
    assert mood("pride")["hue"] == 25


def test_engine_emotion_module_contract():
    """renderkit.emotion must work against the vendored host API surface."""
    from renderkit import emotion as layer

    assert callable(layer.ensure_emotion_model)
    assert hasattr(layer, "score_texts")
    assert layer.MODEL_VERSION
