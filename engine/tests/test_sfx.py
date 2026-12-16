from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from renderkit.sfx import audio_cpp_command, mix_into_track
from renderkit.spec import Project, RenderSettings, SfxEvent


def test_sfx_spec_defaults_to_ai():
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
    assert all(e.provider == "stable-audio" for e in p.sfx)
    assert p.render.sfx_provider == "stable-audio"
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


def test_audio_cpp_command_shape(tmp_path):
    cmd = audio_cpp_command(
        "cinematic whoosh",
        2.0,
        8,
        42,
        tmp_path / "out.wav",
        binary=tmp_path / "audiocpp_cli",
        model=tmp_path / "model.gguf",
        threads=2,
    )
    assert cmd[0].endswith("audiocpp_cli")
    assert "--task" in cmd and "gen" in cmd
    assert "--family" in cmd and "stable_audio" in cmd
    assert "--backend" in cmd and "cpu" in cmd
    assert "--text" in cmd and "cinematic whoosh" in cmd
    assert "--duration-seconds" in cmd and "2.000" in cmd
    assert "--num-inference-steps" in cmd and "8" in cmd
    assert "--seed" in cmd and "42" in cmd


def test_mix_into_track_places_effect(tmp_path):
    sr = 24000
    track = np.zeros(sr * 3, dtype=np.float32)
    event = SfxEvent(name="hit", prompt="hit", start=1.0, duration=0.5, volume=0.8)
    wav = tmp_path / "hit.wav"
    sf.write(str(wav), np.ones(int(0.5 * sr), dtype=np.float32) * 0.5, sr)
    files = {"hit": (wav, 0.5)}
    mixed = mix_into_track(track, [event], files, sr)
    assert len(mixed) == len(track)
    assert np.max(np.abs(mixed[int(1.0 * sr) : int(1.5 * sr)])) > 0.05
    assert np.max(np.abs(mixed[: int(0.9 * sr)])) == 0


def test_generate_project_sfx_uses_ai_model(tmp_path, monkeypatch):
    from renderkit.sfx import generate_project_sfx

    monkeypatch.setenv("AUDIO_CPP_BIN", str(tmp_path / "fake-audio"))
    monkeypatch.setenv("RENDERKIT_SFX_MODEL", str(tmp_path / "fake.gguf"))
    (tmp_path / "fake-audio").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "fake-audio").chmod(0o755)
    (tmp_path / "fake.gguf").write_bytes(b"gguf")
    project = Project.model_validate(
        {
            "id": "sfx-test",
            "title": "SFX",
            "scenes": [{"id": "s", "narration": "x"}],
            "sfx": [{"name": "whoosh", "prompt": "whoosh", "duration": 0.4}],
        }
    )
    # The fake runtime cannot produce audio; generation must raise, never fall back.
    with pytest.raises(RuntimeError):
        generate_project_sfx(project, tmp_path / "bundle")


@pytest.mark.skipif(not __import__("os").environ.get("RENDERKIT_TEST_SFX"), reason="set RENDERKIT_TEST_SFX=1 for a real AI SFX test")
def test_real_ai_sfx(tmp_path):
    event = SfxEvent(name="whoosh", prompt="cinematic whoosh", duration=1.0)
    from renderkit.sfx import generate_sfx

    path, dur = generate_sfx(event, RenderSettings(), tmp_path, cache=False)
    data, sr = sf.read(str(path), dtype="float32")
    assert sr == 24000
    assert len(data) == 24000
    assert np.max(np.abs(data)) > 0.01
