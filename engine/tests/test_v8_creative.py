"""v8 unit tests: the visual kit, the emotion layer, AI BGM and authored transitions.

The heavy, browser-level behaviour (drawing figures, mood palettes, BGM
mixing, authored transition rendering) is proven by e2e renders and release
proofs; these tests pin the pure contracts that must never drift.
"""
from __future__ import annotations

import json

import pytest

from renderkit.spec import Music, Project, Scene, Transition, load_project


def _base(patch: dict | None = None) -> dict:
    base = {
        "id": "v8",
        "title": "v8",
        "voice": {"provider": "none"},
        "scenes": [{"id": "s1", "duration": 1.0}],
    }
    if patch:
        base.update(patch)
    return base


# --------------------------------------------------------------------------
# the runtime contract: the prebuilt library is GONE, the new kit is IN


def test_clock_js_ships_no_prebuilt_transition_library():
    from renderkit.browser import CLOCK_JS

    for gone in ("case 'dip':", "case 'glitch':", "case 'cube':", "case 'whip':", "AUTO_POOL"):
        assert gone not in CLOCK_JS, f"the prebuilt transition library must stay deleted ({gone})"
    # the authored-transition plumbing IS the runtime
    for needle in ("__rkTransitionCustom", "--rk-pin", "--rk-pout", "trCtx", "emotion.label"):
        assert needle in CLOCK_JS, needle


def test_runtime_ships_vec_human_and_emotion_layers():
    from renderkit.browser import CLOCK_JS, RKV_JS

    for needle in ("V.capsule", "V.blob", "V.gradRadial", "H.rig", "H.draw"):
        assert needle in RKV_JS, needle
    assert "Object.assign(rk, { vec: V, human: H })" in RKV_JS, "RKV exports vec+human"
    for needle in ("rk.emotion", "--rk-emo-hue", "--rk-emo-energy", "--rk-emo-valence", "__rkEmotionHook"):
        assert needle in CLOCK_JS, needle
    # the sentence layer + beatSwap stay (v7 work is not allowed to regress)
    for needle in ("rk.sentence", "beatSwap", "__rkSentenceHook", "--rk-a-bass"):
        assert needle in CLOCK_JS, needle


def test_rkv_exports_vec_and_human():
    from renderkit.browser import RKV_JS

    assert "Object.assign(rk, { vec: V, human: H })" in RKV_JS


# --------------------------------------------------------------------------
# the spec: music source "ai", emotion-ready transitions, data passthrough


def test_music_source_ai_is_valid_and_flagged():
    m = Music(source="ai", mood="joy", volume=0.2, seed=7, params={"tempo": 120})
    assert m.is_ai is True
    p = load_project(_base({"music": {"source": "ai", "mood": "excitement"}}))
    assert p.music is not None and p.music.is_ai
    assert p.music.mood == "excitement"
    plain = load_project(_base({"music": {"source": "https://x/y.mp3"}}))
    assert plain.music.is_ai is False


def test_transition_data_reaches_the_runtime_config():
    tr = Transition(js="window.__rkTransitionCustom = () => {};", data={"colors": ["#111"]})
    from renderkit.transitions import normalize_transition

    cfg = normalize_transition(tr)
    assert cfg["data"] == {"colors": ["#111"]}


# --------------------------------------------------------------------------
# the emotion layer: alignment with the runtime sentence merge + fail-soft


def _fake_cues(scene_sentences: list[list[str]]):
    """Global cues with sentence metadata like captions.build_cues makes them."""
    cues, t = [], 0.0
    for si, sentence in enumerate(scene_sentences):
        for w in sentence:
            cues.append({
                "start": t, "end": t + 0.5, "text": w,
                "sentence": si, "sentences": len(scene_sentences),
                "words": [{"start": t, "end": t + 0.5, "word": w}],
            })
            t += 0.5
    return cues


class _StubModel:
    """Returns a deterministic mood per text: len(text) % 28."""

    labels = [f"lab{i}" for i in range(28)]

    def raw_scores(self, texts):
        out = []
        for t in texts:
            scores = {lab: 0.01 for lab in self.labels}
            scores["fear"] = 0.9 if "scared" in t else 0.02
            out.append(scores)
        return out


def test_project_emotions_merges_sentences_like_the_runtime(tmp_path, monkeypatch):
    from renderkit import emotion as emotion_layer

    monkeypatch.setattr(emotion_layer._Scorer, "get", classmethod(lambda cls: _StubModel()))
    monkeypatch.setattr(
        "emotion.labels.mood",
        lambda label: {"hue": 265, "energy": 0.8, "valence": -0.8, "bgm": {}},
    )

    project = load_project(_base({
        "scenes": [
            {"id": "s1", "duration": 2.0, "narration": "I am scared. Very scared indeed."},
            {"id": "s2", "duration": 1.0, "narration": "Calm waters now."},
        ],
    }))
    cues = _fake_cues([
        ["I", "am", "scared."],
        ["Very", "scared", "indeed."],
        ["Calm", "waters", "now."],
    ])
    # scene 1 spans 2s (120 frames @ 60fps) so both of its sentences land
    # inside it; scene 2 starts at the 2s mark
    timings = [
        {"start_frame": 0, "frames": 120},
        {"start_frame": 120, "frames": 60},
    ]
    data = emotion_layer.project_emotions(project, cues, timings, "{{text}}")
    assert data["available"] is True
    # per scene, one mood per MERGED sentence (2 + 1)
    assert len(data["scenes"]["s1"]["moods"]) == 2
    assert len(data["scenes"]["s2"]["moods"]) == 1
    assert data["scenes"]["s1"]["arc"] == ["fear", "fear"]
    assert data["arc"] == ["fear", "fear", "fear"]


def test_emotion_layer_fails_soft_without_the_model(monkeypatch):
    from renderkit import emotion as emotion_layer

    monkeypatch.setattr(emotion_layer._Scorer, "get", classmethod(lambda cls: None))
    monkeypatch.setattr(emotion_layer._Scorer, "error", classmethod(lambda cls: "no model"))
    project = load_project(_base({"scenes": [{"id": "s1", "duration": 1, "narration": "hello."}]}))
    data = emotion_layer.project_emotions(
        project, _fake_cues([["hello."]]), [{"start_frame": 0, "frames": 60}], "{{text}}"
    )
    assert data["available"] is False
    assert data["error"]
    assert emotion_layer.emotion_summary(data)["available"] is False


def test_emotion_summary_counts_the_arc():
    from renderkit.emotion import emotion_summary

    s = emotion_summary({"available": True, "model": "m", "arc": ["joy", "joy", "fear"]})
    assert s["sentences_scored"] == 3
    assert s["dominant_mix"][0]["label"] == "joy"


def test_scene_emotions_payload_shape(tmp_path):
    """render_chunk injects per-scene records; the payload key is 'emotions'."""
    from renderkit.browser import _init_script

    project = load_project(_base())
    scene = project.scenes[0]
    script = _init_script(
        project, scene, {"duration": 1.0, "frames": 60, "start_frame": 0}, {},
        emotions={"available": True, "arc": ["joy"], "moods": [{"label": "joy", "hue": 48}]},
    )
    # the JSON payload round-trips through the init script
    import re

    m = re.search(r"const INIT = (\{.*?\});\n", script, re.S)
    assert m, "init payload not found"
    payload = json.loads(m.group(1))
    assert payload["emotions"]["available"] is True
    assert payload["emotions"]["moods"][0]["label"] == "joy"


# --------------------------------------------------------------------------
# AI BGM: deterministic seeds, spec -> engine handoff


def test_bgm_seed_is_deterministic_per_project():
    from renderkit.emotion import project_seed

    assert project_seed("video-1") == project_seed("video-1")
    assert project_seed("video-1") != project_seed("video-2")
    assert 0 <= project_seed("anything") <= 2_147_483_647


def test_compose_bgm_ignores_projects_without_music(tmp_path):
    from renderkit.bgm import compose_bgm

    project = load_project(_base())
    assert project.music is None
    assert compose_bgm(project, {"available": True}, 10.0, tmp_path / "bgm.wav") is None


def test_compose_bgm_fails_soft_when_model_missing(monkeypatch, tmp_path):
    import sys

    from renderkit import bgm as bgm_layer

    project = load_project(_base({"music": {"source": "ai", "mood": "joy"}}))
    # simulate the bgm package being unavailable on this machine
    monkeypatch.setitem(sys.modules, "bgm.pipeline", None)
    monkeypatch.setitem(sys.modules, "bgm.remote", None)
    result = bgm_layer.compose_bgm(project, {"available": True}, 12.0, tmp_path / "bgm.wav")
    assert result is None, "a missing model must skip BGM, never raise"


# --------------------------------------------------------------------------
# the knowledge tools: cookbook + guide + catalog v8


def test_cookbook_and_guide_are_served():
    from renderkit.creative import creative_catalog, transition_guide, visual_cookbook

    cat = creative_catalog()
    assert cat["version"] == "8.1"  # v8.1: the motion-design layer joins the surface
    assert "motion_design" in cat, "v8.1: the catalog must document scene.motion + rk.motion"
    assert "vec_human" in cat and "emotion" in cat
    assert "v8_authored" in cat["transitions"]
    cook = visual_cookbook("boy at home vs gym")
    for section in ("people", "environments", "objects", "motion", "composition_rules"):
        assert section in cook, section
    assert "lifting_reps" in cook["people"] and "gym" in cook["environments"]
    guide = transition_guide()
    assert "hook" in guide["contract"]
    # v9.5: the boundary composite contract + grouped worked examples
    assert "boundary_hook" in guide["contract"]
    assert "__rkBoundaryCustom" in guide["contract"]["boundary_hook"]
    groups = guide["worked_examples"]
    assert isinstance(groups, list) and len(groups) >= 2
    flat = {}
    for g in groups:
        if isinstance(g["examples"], dict):
            flat.update(g["examples"])
        else:
            for ex in g["examples"]:
                flat[ex["name"]] = ex["js"]
    assert len(flat) >= 5
    assert any("__rkBoundaryCustom" in js for js in flat.values())
    assert any("__rkTransitionCustom" in js or "--rk-pin" in js for js in flat.values())


def test_cookbook_recipes_parse_as_js():
    """Every cookbook JS recipe must parse - agents copy-paste these verbatim."""
    import shutil
    import subprocess
    import tempfile

    from renderkit.creative import visual_cookbook

    node = shutil.which("node")
    if not node:
        pytest.skip("node not available for syntax checks")
    cook = visual_cookbook()
    recipes = []
    recipes.extend(cook["people"].values())
    recipes.extend(cook["environments"].values())
    recipes.extend(cook["objects"].values())
    # the "motion" entries are one-line fragments (el/cam vars) by design and
    # are documented as such; the full recipes must parse verbatim.
    for r in recipes:
        body = "const rk = globalThis.rk || {};\n" + r
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(body)
            path = f.name
        try:
            proc = subprocess.run([node, "--check", path], capture_output=True, text=True, timeout=20)
            assert proc.returncode == 0, f"recipe does not parse:\n{proc.stderr}\n---\n{body[:400]}"
        finally:
            import os

            os.unlink(path)


def test_transition_guide_examples_parse_as_js():
    import shutil
    import subprocess
    import tempfile

    from renderkit.creative import transition_guide

    node = shutil.which("node")
    if not node:
        pytest.skip("node not available for syntax checks")
    guide = transition_guide()
    # v9.5: worked_examples is a list of groups (boundary composites with
    # plain js, then the v8 overlay examples with commented spec wrappers)
    groups = guide["worked_examples"]
    if isinstance(groups, dict):
        groups = [{"kind": "legacy", "examples": groups}]
    for group in groups:
        for name, code in (
            (e["name"], e["js"]) if isinstance(e, dict) else (e[0] if isinstance(e, tuple) else "example", e)
            for e in group["examples"]
        ):
            if isinstance(code, dict):
                code = code["js"]
            # the v8 examples document the spec wrapper as comments around
            # the real js/html/css - the whole block must parse verbatim
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(code)
                path = f.name
            try:
                proc = subprocess.run([node, "--check", path], capture_output=True, text=True, timeout=20)
                assert proc.returncode == 0, f"{name} does not parse:\n{proc.stderr}\n---\n{code[:400]}"
            finally:
                import os

                os.unlink(path)


# --------------------------------------------------------------------------
# docs consistency


def test_generated_docs_match_the_python_sources():
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    r = subprocess.run(
        [sys.executable, "scripts/gen_catalog.py", "--check"],
        capture_output=True, text=True, cwd=root,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run(
        [sys.executable, "scripts/gen_schema.py", "--check"],
        capture_output=True, text=True, cwd=root,
    )
    assert r.returncode == 0, r.stdout + r.stderr
