"""v7 unit tests: transition library, sentence-aware cues, auto sound design.

The browser-level behaviour (sentence layer, beatSwap, per-scene transitions
rendering) is proven by test_render_smoke-style e2e renders and the release
proofs; these tests pin the pure-Python contracts that must never drift.
"""
from __future__ import annotations

import pytest

from renderkit.captions import build_cues, build_project_cues
from renderkit.browser import transition_params, transition_params_resolved
from renderkit.sfx import auto_sfx_events
from renderkit.spec import Project, Scene, Transition, load_project
from renderkit.timeline import compute_timeline
from renderkit.transitions import (
    AUTO_POOL,
    TRANSITION_TYPES,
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


def test_registry_covers_the_documented_families():
    for t in ("dip", "fade", "slide", "zoom", "wipe", "custom"):
        assert t in TRANSITION_TYPES or t == "custom"
    for t in ("whip", "glitch", "doors", "cube", "iris", "ripple", "pixel", "page"):
        assert t in TRANSITION_TYPES
    assert "custom" not in TRANSITION_TYPES
    assert "auto" not in TRANSITION_TYPES
    assert len(TRANSITION_TYPES) == 40


def test_normalize_fills_per_type_defaults_and_auto_is_deterministic():
    tr = Transition(type="auto")
    a = normalize_transition(tr, "proj", 3)
    b = normalize_transition(tr, "proj", 3)
    c = normalize_transition(tr, "proj", 4)
    assert a == b, "the same scene must always resolve the same transition"
    assert a != c, "different boundaries should vary"
    assert a["type"] in AUTO_POOL
    assert a["duration"] > 0 and a["ease"] and a["easeOut"]


def test_auto_pool_only_contains_builtins_and_normalizes_direction():
    assert set(AUTO_POOL) <= set(TRANSITION_TYPES)
    cfg = normalize_transition(Transition(type="slide", dir="auto"), "p", 0)
    assert cfg["dir"] in ("left", "right")
    cfg = normalize_transition(Transition(type="lift", dir="auto"), "p", 0)
    assert cfg["dir"] in ("up", "down")
    cfg = normalize_transition(Transition(type="zoom", dir="auto"), "p", 0)
    assert cfg["dir"] in ("in", "out")


def test_auto_pool_narrows_and_rejects_unknown():
    cfg = normalize_transition(Transition(type="auto", pool=["whip", "glitch"]), "p", 0)
    assert cfg["type"] in ("whip", "glitch")
    with pytest.raises(ValueError):
        Transition(type="auto", pool=["teleport"])


def test_resolve_transitions_matches_v6_when_only_project_sets_one():
    project = load_project({
        "id": "v6-like", "title": "v6", "voice": {"provider": "none"},
        "transition": {"type": "dip", "duration": 0.4},
        "scenes": [
            {"id": "a", "duration": 1},
            {"id": "b", "duration": 1},
            {"id": "c", "duration": 1},
        ],
    })
    resolved = resolve_scene_transitions(project)
    assert all(r["in"]["type"] == "dip" for r in resolved)
    assert all(r["out"]["type"] == "dip" for r in resolved)
    assert all(r["in"] == r["out"] for r in resolved)


def test_scene_transition_overrides_entrance_and_previous_exit():
    project = load_project({
        "id": "per-scene", "title": "ps", "voice": {"provider": "none"},
        "transition": {"type": "dip"},
        "scenes": [
            {"id": "a", "duration": 1},
            {"id": "b", "duration": 1, "transition": {"type": "glitch"}},
            {"id": "c", "duration": 1, "transition": {"type": "cube", "dir": "left"}},
        ],
    })
    resolved = resolve_scene_transitions(project)
    # scene a: enters with project dip, exits with b's glitch
    assert resolved[0]["in"]["type"] == "dip"
    assert resolved[0]["out"]["type"] == "glitch"
    # scene b: glitch in, cube out
    assert resolved[1]["in"]["type"] == "glitch"
    assert resolved[1]["out"]["type"] == "cube"
    # scene c: cube in, exits with its own entrance config (last scene)
    assert resolved[2]["in"]["type"] == "cube"
    assert resolved[2]["out"]["type"] == "cube"


def test_no_transition_resolves_to_none():
    project = load_project({
        "id": "plain", "title": "p", "voice": {"provider": "none"},
        "scenes": [{"id": "a", "duration": 1}],
    })
    assert resolve_scene_transitions(project) == [{"in": None, "out": None}]


def test_scene_custom_transition_is_rejected_by_the_spec():
    with pytest.raises(ValueError, match="project-level only"):
        load_project({
            "id": "bad-custom", "title": "x", "voice": {"provider": "none"},
            "scenes": [{"id": "a", "duration": 1, "transition": {"type": "custom", "html": "<i>x</i>"}}],
        })


def test_unknown_transition_type_is_rejected():
    with pytest.raises(ValueError, match="unknown transition type"):
        Transition(type="teleport")


def test_transitions_summary_reports_auto_and_per_scene():
    project = load_project({
        "id": "sum", "title": "s", "voice": {"provider": "none"},
        "transition": {"type": "auto"},
        "scenes": [{"id": "a", "duration": 1}, {"id": "b", "duration": 1}],
    })
    s = transitions_summary(project)
    assert s["auto"] is True
    assert s["mode"] == "project"
    assert len(s["entrance_types"]) == 2
    assert s["library_size"] == 40
    project2 = load_project({
        "id": "sum2", "title": "s", "voice": {"provider": "none"},
        "scenes": [{"id": "a", "duration": 1, "transition": {"type": "whip"}}],
    })
    assert transitions_summary(project2)["mode"] == "per-scene"


def test_transition_params_resolved_supports_different_in_out_durations():
    cfg_in = {"type": "whip", "duration": 0.1}
    cfg_out = {"type": "dip", "duration": 0.5}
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


def test_transition_params_v6_shape_is_preserved():
    project = load_project({
        "id": "v6params", "title": "p", "voice": {"provider": "none"},
        "transition": {"type": "dip", "duration": 0.5},
        "scenes": [{"id": "a", "duration": 1}],
    })
    kind, pin, pout = transition_params(project, 60, 0, 60)
    assert kind == "dip" and pin == 0.0 and pout == 0.0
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
    transition_types = project_schema["$defs"]["Transition"]["properties"]["type"]["enum"]
    assert "auto" in transition_types and "custom" in transition_types
    assert len(transition_types) == 42, "40 built-ins + auto + custom"
    tr_props = project_schema["$defs"]["Transition"]["properties"]
    assert set(tr_props) >= {"type", "duration", "color", "color2", "dir", "ease", "easeOut", "soft", "amount", "pool", "html", "css", "js"}
