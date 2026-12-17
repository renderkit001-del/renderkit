from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from renderkit.spec import Project
from renderkit.timeline import (
    build_audio_track,
    compute_timeline,
    plan_chunks,
    total_frames,
    write_timing_files,
)


def project(duration_overrides=None, fps=60, voice="kokoro"):
    scenes = []
    for i, sid in enumerate(["a", "b", "c", "d"]):
        scene = {"id": sid, "narration": f"scene {i} narration"}
        if duration_overrides and sid in duration_overrides:
            scene["duration"] = duration_overrides[sid]
        scenes.append(scene)
    return Project.model_validate(
        {"id": "tl-test", "title": "Timeline test", "fps": fps, "voice": {"provider": voice}, "scenes": scenes}
    )


def test_durations_and_exact_frames():
    p = project(fps=60)
    voice = {"a": 1.0, "b": 2.0, "c": 0.5, "d": 1.5}
    timings = compute_timeline(p, voice)
    assert len(timings) == 4
    for t in timings:
        assert t.frames == int(round(t.duration * p.fps))
    assert [t.start_frame for t in timings] == [0, timings[0].frames, timings[0].frames + timings[1].frames,
                                                total_frames(timings[:3])]
    # lead_in 0.15 + voice + tail 0.35
    assert timings[0].duration == pytest.approx(1.5, abs=0.02)
    assert total_frames(timings) == sum(t.frames for t in timings)


def test_explicit_duration_shorter_than_audio_is_extended():
    p = project(duration_overrides={"a": 0.2})
    timings = compute_timeline(p, {"a": 1.0})
    assert timings[0].duration >= 1.0


def test_chunks_cover_all_frames_and_never_split_scenes():
    p = project(fps=60)
    voice = {s.id: 2.0 for s in p.scenes}
    timings = compute_timeline(p, voice)
    chunks = plan_chunks(timings, 60, 5.0, 3)
    assert chunks[0].start_frame == 0
    assert chunks[-1].end_frame == total_frames(timings)
    assert sum(c.frames for c in chunks) == total_frames(timings)
    covered = []
    for c in chunks:
        covered.extend(c.scene_indices)
    assert covered == list(range(len(p.scenes)))
    assert len(chunks) <= 3


def test_max_chunks_is_respected():
    p = project(fps=60)
    timings = compute_timeline(p, {s.id: 2.0 for s in p.scenes})
    chunks = plan_chunks(timings, 60, 5.0, 2)
    assert len(chunks) <= 2
    assert sum(c.frames for c in chunks) == total_frames(timings)


def test_chunk_boundaries_align_to_scene_starts():
    p = project(fps=60)
    timings = compute_timeline(p, {s.id: 2.0 for s in p.scenes})
    chunks = plan_chunks(timings, 60, 10.0, 12)
    for c in chunks:
        assert c.start_frame == timings[c.scene_indices[0]].start_frame
        assert c.end_frame == timings[c.scene_indices[-1]].end_frame


def test_audio_track_places_narration_at_scene_offsets(tmp_path):
    p = project(fps=60)
    sr = 24000
    files = {}
    durations = {}
    for s in p.scenes:
        path = tmp_path / f"{s.id}.wav"
        audio = np.zeros(int(0.5 * sr), dtype=np.float32)
        audio[1000:2000] = 0.5
        sf.write(str(path), audio, sr)
        files[s.id] = str(path)
        durations[s.id] = 0.5
    timings = compute_timeline(p, durations, files)
    out = tmp_path / "narration.wav"
    build_audio_track(p, timings, out)
    data, out_sr = sf.read(str(out), dtype="float32")
    assert out_sr == sr
    assert len(data) >= int(timings[-1].end_frame / p.fps * sr)
    second_start = int((timings[1].start_frame / p.fps + timings[1].voice_offset) * sr)
    assert np.max(np.abs(data[second_start + 1000 : second_start + 2000])) > 0.4
    # before the second scene there is only the first scene's short narration
    assert np.max(np.abs(data[: max(0, timings[1].start_frame // p.fps * sr - 2000)])) < 0.9


def test_write_timing_files(tmp_path):
    p = project(fps=30)
    timings = compute_timeline(p, {s.id: 1.0 for s in p.scenes})
    chunks = plan_chunks(timings, 30, 10.0, 5)
    write_timing_files(tmp_path, timings, chunks, 30)
    import json

    timeline = json.loads((tmp_path / "timeline.json").read_text())
    ch = json.loads((tmp_path / "chunks.json").read_text())
    assert timeline["fps"] == 30
    assert len(timeline["scenes"]) == 4
    assert ch["count"] == len(chunks)
    assert timeline["total_frames"] == sum(t.frames for t in timings)


def test_caption_time_is_scene_global():
    from renderkit.browser import caption_time

    timing = {"start_frame": 721}
    assert caption_time(timing, 0.5, 60) == pytest.approx(721 / 60 + 0.5)


def test_transition_alpha_hookless_fallback():
    from renderkit.browser import transition_alpha
    from renderkit.spec import Project

    tr = {"duration": 0.5, "html": "<div class='veil'></div>"}
    p = Project.model_validate({"id": "t", "title": "T", "transition": tr, "scenes": [{"id": "s", "narration": "x"}]})
    assert transition_alpha(p, 60, 0, 60) == pytest.approx(1.0)
    assert transition_alpha(p, 60, 15, 60) == pytest.approx(0.5)
    # exit ramp begins right after the halfway point (frame 30 of 60, d=30)
    assert transition_alpha(p, 60, 30, 60) == pytest.approx(1 / 30)
    # The exit ramp now reaches full coverage on the final frame, so the dip
    # out of one scene meets the dip into the next with no one-frame pop.
    assert transition_alpha(p, 60, 45, 60) == pytest.approx(16 / 30)
    assert transition_alpha(p, 60, 59, 60) == pytest.approx(1.0)
    plain = Project.model_validate({"id": "t", "title": "T", "scenes": [{"id": "s", "narration": "x"}]})
    assert transition_alpha(plain, 60, 10, 60) == 0.0


def test_transition_params_types():
    from renderkit.browser import transition_params, transition_alpha
    from renderkit.spec import Project

    # v8: authored transitions (no types). Timing is the same math as v7.
    tr = {"duration": 0.5, "html": "<i></i>"}
    p = Project.model_validate({"id": "t", "title": "T", "transition": tr, "scenes": [{"id": "s", "narration": "x"}]})
    t, pin, pout = transition_params(p, 60, 0, 60)
    assert t == "authored" and pin == 0.0 and pout == 0.0
    t, pin, pout = transition_params(p, 60, 30, 60)
    assert t == "authored" and pin == 1.0 and pout == pytest.approx(1 / 30)
    t, pin, pout = transition_params(p, 60, 59, 60)
    assert pout == pytest.approx(1.0)
    p = Project.model_validate({"id": "t", "title": "T", "scenes": [{"id": "s", "narration": "x"}]})
    assert transition_params(p, 60, 10, 60) == ("none", 1.0, 0.0)
