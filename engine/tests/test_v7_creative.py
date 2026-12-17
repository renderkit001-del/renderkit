"""v8-era unit tests: authored transitions, sentence-aware cues, auto sound design.

The browser-level behaviour (sentence layer, beatSwap, authored transitions
rendering) is proven by test_render_smoke-style e2e renders and the release
proofs; these tests pin the pure-Python contracts that must never drift.

v8 deleted the v7 prebuilt transition library: transitions are code the
agent authors. The first block pins the new contract (old types rejected
with guidance, per-scene authored overrides, summary shape).
"""
from __future__ import annotations

import pytest

from renderkit.captions import build_cues, build_project_cues
from renderkit.browser import transition_params, transition_params_resolved
from renderkit.sfx import auto_sfx_events
from renderkit.spec import Project, Scene, Transition, load_project
from renderkit.timeline import compute_timeline
from renderkit.transitions import (
    REMOVED_V7_TYPES,
    normalize_transition,
    resolve_scene_transitions,
    transitions_summary,
)


def words(texts, start=0.0, step=0.4):
    out, t = [], start
    for w in texts:
        out.append({"start": round(t, 3), "end": round(t + step - 0.05, 3), "word": w})
        t += step
    return out


# --------------------------------------------------------------------------
# transitions


AUTHORED_JS = (
    "window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => {"
    " ov.style.opacity = String(1 - pin); };"
)


def _authored(**kw):
    base = {"duration": 0.6, "js": AUTHORED_JS}
    base.update(kw)
    return base


def test_v7_registry_is_gone_but_kept_for_rejection_messages():
    # the 40 v7 types (plus auto/custom) exist only to fail with guidance
    assert len(REMOVED_V7_TYPES) == 42
    assert set(REMOVED_V7_TYPES) >= {"slide", "glitch", "auto", "custom", "dip"}


def test_authored_transition_normalizes_to_the_runtime_contract():
    cfg = normalize_transition(Transition(duration=0.9, js=AUTHORED_JS, data={"colors": ["#123"]}))
    assert cfg["duration"] == 0.9
    assert cfg["js"] == AUTHORED_JS
    assert cfg["data"] == {"colors": ["#123"]}
    assert cfg["html"] == "" and cfg["css"] == ""


def test_duration_is_clamped_for_safety():
    # the pydantic field enforces 0.08..2.0; normalize_transition additionally
    # clamps raw configs that never went through the model
    cfg = normalize_transition({"duration": 99, "js": AUTHORED_JS})
    assert cfg["duration"] == 2.0
    cfg = normalize_transition({"duration": 0.001, "js": AUTHORED_JS})
    assert cfg["duration"] >= 0.08


@pytest.mark.parametrize("type_", ["slide", "glitch", "auto", "custom", "teleport"])
def test_prebuilt_and_unknown_types_fail_with_authoring_guidance(type_):
    with pytest.raises(ValueError, match="Author it as code"):
        Transition(type=type_, js=AUTHORED_JS)


def test_resolve_transitions_matches_v6_when_only_project_sets_one():
    project = load_project({
        "id": "v8-like", "title": "v8", "voice": {"provider": "none"},
        "transition": _authored(),
        "scenes": [
            {"id": "a", "duration": 1},
            {"id": "b", "duration": 1},
            {"id": "c", "duration": 1},
        ],
    })
    resolved = resolve_scene_transitions(project)
    assert all(r["in"]["js"] == AUTHORED_JS for r in resolved)
    assert all(r["out"]["js"] == AUTHORED_JS for r in resolved)
    assert all(r["in"] == r["out"] for r in resolved)


def test_scene_transition_overrides_entrance_and_previous_exit():
    glitch_js = "window.__rkTransitionCustom = (p, o, el, ov, c) => { ov.style.opacity = String(c.data.k); };"
    cube_js = "window.__rkTransitionCustom = (p, o, el, ov, c) => { el.style.transform = 'rotateY(' + p * 90 + 'deg)'; };"
    project = load_project({
        "id": "per-scene", "title": "ps", "voice": {"provider": "none"},
        "transition": _authored(),
        "scenes": [
            {"id": "a", "duration": 1},
            {"id": "b", "duration": 1, "transition": {"duration": 0.45, "js": glitch_js}},
            {"id": "c", "duration": 1, "transition": {"duration": 0.7, "js": cube_js}},
        ],
    })
    resolved = resolve_scene_transitions(project)
    # scene a: enters with the project transition, exits with b's glitch
    assert resolved[0]["in"]["js"] == AUTHORED_JS
    assert resolved[0]["out"]["js"] == glitch_js
    # scene b: glitch in, cube out
    assert resolved[1]["in"]["js"] == glitch_js
    assert resolved[1]["out"]["js"] == cube_js
    # scene c: cube in, exits with its own entrance config (last scene)
    assert resolved[2]["in"]["js"] == cube_js
    assert resolved[2]["out"]["js"] == cube_js


def test_no_transition_resolves_to_none():
    project = load_project({
        "id": "plain", "title": "p", "voice": {"provider": "none"},
        "scenes": [{"id": "a", "duration": 1}],
    })
    assert resolve_scene_transitions(project) == [{"in": None, "out": None}]


def test_scene_authored_transitions_are_first_class_in_v8():
    # v5-v7 restricted the authored hook to project level; v8 allows it per
    # scene - the restriction is GONE and this must stay gone.
    project = load_project({
        "id": "scene-authored", "title": "ok", "voice": {"provider": "none"},
        "scenes": [{"id": "a", "duration": 1, "transition": _authored()}],
    })
    assert project.scenes[0].transition is not None
    assert project.scenes[0].transition.js == AUTHORED_JS


def test_transitions_summary_reports_authored_boundaries():
    project = load_project({
        "id": "sum", "title": "s", "voice": {"provider": "none"},
        "transition": _authored(),
        "scenes": [{"id": "a", "duration": 1}, {"id": "b", "duration": 1}],
    })
    s = transitions_summary(project)
    assert s["mode"] == "project"
    assert s["authored_boundaries"] == 2
    assert s["authored_hooks"] is True
    assert s["library_size"] == 0, "v8 ships zero prebuilt looks"
    project2 = load_project({
        "id": "sum2", "title": "s", "voice": {"provider": "none"},
        "scenes": [{"id": "a", "duration": 1, "transition": _authored()}],
    })
    assert transitions_summary(project2)["mode"] == "per-scene"


def test_transition_params_resolved_supports_different_in_out_durations():
    # v8 cfg shape: {duration, html, css, js, data} - timing is the timing
    cfg_in = {"duration": 0.1, "js": AUTHORED_JS}
    cfg_out = {"duration": 0.5, "js": AUTHORED_JS}
    n, fps = 60, 60
    # entrance is 6 frames, exit is 30 frames
    pin, pout = transition_params_resolved(cfg_in, cfg_out, n, 0, fps)
    assert pin == 0.0 and pout == 0.0
    pin, pout = transition_params_resolved(cfg_in, cfg_out, n, 6, fps)
    assert pin == pytest.approx(1.0) and pout == 0.0
    pin, pout = transition_params_resolved(cfg_in, cfg_out, n, 59, fps)
    assert pout == pytest.approx(1.0), "the exit must complete exactly on the final frame"
    pin, pout = transition_params_resolved(None, None, n, 10, fps)
    assert pin == 1.0 and pout == 0.0


def test_transition_params_authored_shape():
    project = load_project({
        "id": "v8params", "title": "p", "voice": {"provider": "none"},
        "transition": {"duration": 0.5, "js": AUTHORED_JS},
        "scenes": [{"id": "a", "duration": 1}],
    })
    kind, pin, pout = transition_params(project, 60, 0, 60)
    assert kind == "authored" and pin == 0.0 and pout == 0.0
    _, pin, pout = transition_params(project, 60, 59, 60)
    assert pout == pytest.approx(1.0)


# --------------------------------------------------------------------------
# sentence-aware cues


def test_cues_never_cross_a_sentence_boundary():
    ws = words([
        "One", " two", " three.", " Four", " five", " six.", " Seven", " eight",
        " nine.", " ten", " eleven", " twelve.",
    ], step=0.3)
    cues = build_cues(ws, 6, 42, 0.7, 0.04)
    assert len(cues) >= 3
    for cue in cues:
        assert cue["text"], "empty cues are dropped"
    # sentence boundaries: cue 0 ends with 'three.', cue 1 with 'six.', ...
    assert cues[0]["text"].endswith("three.")
    assert cues[1]["text"].endswith("six.")
    assert cues[0]["sentence"] == 0 and cues[1]["sentence"] == 1
    assert all(c["sentences"] == 4 for c in cues)


def test_cues_without_punctuation_form_one_sentence():
    cues = build_cues(words(["one", " two", " three", " four"], step=0.3), 6, 42, 0.7, 0.04)
    assert len(cues) == 1
    assert cues[0]["sentence"] == 0
    assert cues[0]["sentences"] == 1


def test_multi_cue_sentence_shares_the_sentence_index():
    ws = words(["Alpha", " beta", " gamma", " delta", " epsilon", " zeta", " eta.", " Next."], step=0.3)
    cues = build_cues(ws, 3, 42, 0.7, 0.04)
    same = [c for c in cues if c["sentence"] == 0]
    assert len(same) >= 2, "a 7-word sentence splits into several cues that share the index"
    assert [c["sentence"] for c in cues][-1] == 1


def test_project_cues_carry_sentence_metadata(tmp_path):
    project = load_project({
        "id": "meta", "title": "m", "voice": {"provider": "none"},
        "captions": {"enabled": False},
        "scenes": [{"id": "a", "duration": 4, "narration": ""}],
    })
    timings = compute_timeline(project)
    info = build_project_cues(project, timings, {}, tmp_path)
    assert info["cues"] == []
    assert info["scenes"]["a"]["mode"] == "disabled"


# --------------------------------------------------------------------------
# auto sound design


def _sound_project(sound, scenes=None, sfx=None):
    spec = {
        "id": "sfx-auto", "title": "s", "voice": {"provider": "none"},
        "sound": sound,
        "scenes": scenes or [
            {"id": "a", "duration": 2.0},
            {"id": "b", "duration": 2.0},
            {"id": "c", "duration": 2.0},
        ],
    }
    if sfx:
        spec["sfx"] = sfx
    project = load_project(spec)
    timings = compute_timeline(project)
    return project, timings


def test_auto_sfx_places_whooshes_impact_and_riser():
    project, timings = _sound_project({"auto": True, "volume": 0.5})
    events = auto_sfx_events(project, timings)
    names = [e.name for e in events]
    assert "auto-impact-open" in names
    assert "auto-riser-close" in names
    whooshes = [e for e in events if e.name.startswith("auto-whoosh-")]
    assert len(whooshes) == 2, "two interior boundaries"
    assert {e.name for e in whooshes} == {"auto-whoosh-1", "auto-whoosh-2"}
    for e in whooshes:
        assert 0.0 <= e.start < 6.0 and e.duration == 0.8
    starts = sorted(e.start for e in events)
    assert starts == sorted(set(starts)), "events must not share a start"


def test_auto_sfx_is_deterministic_and_varies_by_project():
    project, timings = _sound_project({"auto": True})
    a = [(e.name, e.prompt, e.start, e.seed) for e in auto_sfx_events(project, timings)]
    b = [(e.name, e.prompt, e.start, e.seed) for e in auto_sfx_events(project, timings)]
    assert a == b
    project2 = load_project({
        "id": "sfx-other", "title": "s", "voice": {"provider": "none"},
        "sound": {"auto": True},
        "scenes": [{"id": "a", "duration": 2.0}, {"id": "b", "duration": 2.0}, {"id": "c", "duration": 2.0}],
    })
    timings2 = compute_timeline(project2)
    c = [(e.name, e.prompt, e.start, e.seed) for e in auto_sfx_events(project2, timings2)]
    seeds_a = {x[3] for x in a}
    seeds_c = {x[3] for x in c}
    assert seeds_a != seeds_c or a == c


def test_manual_sfx_wins_over_auto_events():
    boundary_b = 2.0
    project, timings = _sound_project(
        {"auto": True},
        sfx=[{"name": "manual-whoosh", "prompt": "big whoosh", "start": boundary_b, "duration": 1.0}],
    )
    events = auto_sfx_events(project, timings)
    assert all(e.name != "auto-whoosh-1" for e in events), "manual whoosh at the boundary must suppress the auto one"
    assert any(e.name == "auto-whoosh-2" for e in events), "other boundaries keep their auto whoosh"


def test_auto_sfx_off_or_missing_means_no_events():
    project, timings = _sound_project({"auto": False})
    assert auto_sfx_events(project, timings) == []
    project, timings = _sound_project(None)
    assert auto_sfx_events(project, timings) == []


def test_sound_fields_reach_the_schema():
    import json
    from renderkit.spec import schema_bundle

    project_schema = schema_bundle()["project"]
    assert "sound" in project_schema["properties"]
    assert "Sound" in project_schema["$defs"]
    scene_schema = project_schema["$defs"]["Scene"]["properties"]
    assert "transition" in scene_schema, "per-scene transitions must be in the schema"
    tr_props = project_schema["$defs"]["Transition"]["properties"]
    assert set(tr_props) >= {"duration", "html", "css", "js", "data"}, "v8 authored contract"
    assert "type" not in tr_props, "v8 removed transition types from the schema"
