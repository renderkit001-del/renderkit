from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from renderkit.spec import Project, RenderSettings, SfxEvent
from renderkit.sfx import generate_sfx, mix_into_track, synth_procedural, _select_synth


def test_sfx_spec_and_project_validation():
    p = Project.model_validate(
        {
            "id": "sfx-test",
            "title": "SFX",
            "scenes": [{"id": "s", "narration": "x"}],
            "sfx": [
                {"name": "whoosh", "prompt": "a whoosh", "duration": 1.5, "start": 2.0},
                {"name": "impact", "prompt": "an impact", "duration": 1.0},
            ],
        }
    )
    assert len(p.sfx) == 2
    with pytest.raises(Exception):
        Project.model_validate(
            {
                "id": "sfx-test",
                "title": "SFX",
                "scenes": [{"id": "s", "narration": "x"}],
                "sfx": [
                    {"name": "whoosh", "prompt": "a whoosh"},
                    {"name": "whoosh", "prompt": "another"},
                ],
            }
        )


@pytest.mark.parametrize("prompt,key", [
    ("cinematic whoosh transition", "whoosh"),
    ("a heavy impact hit", "impact"),
    ("rain on a tin roof", "rain"),
    ("a rising riser", "riser"),
    ("soft ambient drone", "drone"),
    ("something else entirely", "cinematic"),
])
def test_select_synth(prompt, key):
    assert _select_synth(prompt) == key


@pytest.mark.parametrize("prompt", ["whoosh", "impact", "rain", "chime"])
def test_procedural_duration_and_peak(tmp_path, prompt):
    out = tmp_path / "s.wav"
    synth_procedural(prompt, 1.2, out, seed=5)
    data, sr = sf.read(str(out), dtype="float32")
    assert sr == 24000
    assert len(data) == int(1.2 * 24000)
    assert not np.isnan(data).any()
    assert 0.2 < float(np.max(np.abs(data))) <= 1.0


def test_generate_sfx_falls_back_to_procedural_without_hf_token(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGING_FACE_TOKEN", raising=False)
    monkeypatch.delenv("HUGGINGFACE_TOKEN", raising=False)
    event = SfxEvent(name="boom", prompt="a deep boom", duration=0.6, provider="stable-audio")
    path, dur = generate_sfx(event, RenderSettings(), tmp_path, cache=False)
    assert path.exists() and path.stat().st_size > 1000
    assert dur == 0.6


def test_mix_into_track_places_effect():
    sr = 24000
    track = np.zeros(sr * 3, dtype=np.float32)
    event = SfxEvent(name="hit", prompt="hit", start=1.0, duration=0.5, volume=0.8)
    files = {"hit": (None, 0.5)}
    # generate a real file for the mixer
    from pathlib import Path
    import tempfile

    tmp = Path(tempfile.mkdtemp()) / "hit.wav"
    synth_procedural("hit", 0.5, tmp, seed=1)
    files["hit"] = (tmp, 0.5)
    mixed = mix_into_track(track, [event], files, sr)
    assert len(mixed) == len(track)
    assert np.max(np.abs(mixed[int(1.0 * sr) : int(1.5 * sr)])) > 0.05
    assert np.max(np.abs(mixed[: int(0.9 * sr)])) == 0


def test_generate_project_sfx(tmp_path):
    from renderkit.sfx import generate_project_sfx

    project = Project.model_validate(
        {
            "id": "sfx-test",
            "title": "SFX",
            "scenes": [{"id": "s", "narration": "x"}],
            "sfx": [{"name": "whoosh", "prompt": "whoosh", "duration": 0.4}],
        }
    )
    files = generate_project_sfx(project, tmp_path)
    assert "whoosh" in files
    assert files["whoosh"][0].exists()
