"""v9 unit tests: multi-BGM storytelling, act moods, emotion visibility.

The heavy composition runs on the Actions runner (keyless models); these
tests pin the pure contracts that must never drift: the spec validation,
window resolution, the equal-power crossfade mixer, the neutral-aware act
mood picker and the emotion/bgm visibility in the gallery.
"""
from __future__ import annotations

import numpy as np
import pytest

from renderkit.spec import BgmTrack, Project, load_project


def _base(patch: dict | None = None) -> dict:
    base = {
        "id": "v9",
        "title": "v9",
        "voice": {"provider": "none"},
        "scenes": [
            {"id": "act1a", "duration": 4.0},
            {"id": "act1b", "duration": 4.0},
            {"id": "act2a", "duration": 4.0},
            {"id": "act3a", "duration": 4.0},
        ],
    }
    if patch:
        base.update(patch)
    return base


def _tracks(*items: dict) -> list[dict]:
    out = []
    for item in items:
        track = {"source": "ai", "volume": 0.12}
        track.update(item)
        out.append(track)
    return out


# --------------------------------------------------------------------------
# spec: bgm_tracks validation


def test_bgm_tracks_scenes_windows_are_valid():
    project = load_project(
        _base(
            {
                "bgm_tracks": _tracks(
                    {"id": "calm", "scenes": ["act1a", "act1b"], "mood": "caring"},
                    {"id": "storm", "scenes": ["act2a"], "mood": "fear", "crossfade": 2.0},
                    {"id": "win", "scenes": ["act3a"], "mood": "pride"},
                )
            }
        )
    )
    assert [t.id for t in project.bgm_tracks] == ["calm", "storm", "win"]
    assert project.bgm_tracks[1].crossfade == 2.0
    assert project.bgm_tracks[0].is_ai
    assert project.music is None


def test_music_and_bgm_tracks_are_mutually_exclusive():
    base = _base(
        {
            "music": {"source": "ai"},
            "bgm_tracks": _tracks({"id": "a", "end": 8.0}),
        }
    )
    with pytest.raises(Exception, match="not both"):
        load_project(base)


def test_bgm_track_ids_must_be_unique():
    base = _base(
        {
            "bgm_tracks": _tracks({"id": "dupe", "end": 8.0}, {"id": "dupe", "end": 16.0}),
        }
    )
    with pytest.raises(Exception, match="unique"):
        load_project(base)


def test_bgm_track_unknown_scene_is_rejected():
    base = _base(
        {
            "bgm_tracks": _tracks({"id": "ghost", "scenes": ["nope"]}),
        }
    )
    with pytest.raises(Exception, match="unknown scene"):
        load_project(base)


def test_bgm_track_bad_window_is_rejected():
    with pytest.raises(Exception, match="greater than start"):
        load_project(_base({"bgm_tracks": _tracks({"id": "flip", "start": 10.0, "end": 5.0})}))
    with pytest.raises(Exception, match="needs scenes, start or end"):
        load_project(_base({"bgm_tracks": _tracks({"id": "lost"})}))


def test_bgm_track_id_must_be_a_slug():
    with pytest.raises(Exception, match="bgm track id"):
        load_project(_base({"bgm_tracks": _tracks({"id": "Bad Id", "end": 5.0})}))


def test_pinned_mood_must_be_a_real_emotion_label():
    # a typo like 'exited' used to pass and silently compose NEUTRAL music
    with pytest.raises(Exception, match="28 emotion labels"):
        load_project(_base({"music": {"source": "ai", "mood": "exited"}}))
    with pytest.raises(Exception, match="28 emotion labels"):
        load_project(
            _base({"bgm_tracks": _tracks({"id": "a", "end": 5.0, "mood": "hapy"})})
        )
    project = load_project(
        _base({"bgm_tracks": _tracks({"id": "a", "end": 5.0, "mood": "excitement"})})
    )
    assert project.bgm_tracks[0].mood == "excitement"


def test_emotion_labels_match_the_emotion_package():
    from emotion.labels import LABELS

    from renderkit.spec import EMOTION_LABELS

    assert set(EMOTION_LABELS) == set(LABELS)
    assert len(EMOTION_LABELS) == 28


def test_bgm_track_file_source_is_valid():
    project = load_project(
        _base({"bgm_tracks": _tracks({"id": "clip", "source": "https://example.com/a.mp3", "end": 6.0})})
    )
    assert not project.bgm_tracks[0].is_ai
    assert project.bgm_tracks[0].source == "https://example.com/a.mp3"


# --------------------------------------------------------------------------
# window resolution


def _windows(tracks: list[dict], spans=None, total=16.0):
    from renderkit.bgm import resolve_track_windows

    project = load_project(_base({"bgm_tracks": _tracks(*tracks)}))
    spans = spans or {
        "act1a": (0.0, 4.0),
        "act1b": (4.0, 8.0),
        "act2a": (8.0, 12.0),
        "act3a": (12.0, 16.0),
    }
    return resolve_track_windows(project.bgm_tracks, spans, total), project


def test_windows_from_scenes_and_chaining():
    (resolved, _p) = _windows(
        [
            {"id": "a", "scenes": ["act1a", "act1b"]},
            {"id": "b", "scenes": ["act2a"]},
            {"id": "c", "scenes": ["act3a"]},
        ]
    )
    assert [r[1] for r in resolved] == [0.0, 8.0, 12.0]
    assert [r[2] for r in resolved] == [8.0, 12.0, 16.0]


def test_windows_explicit_seconds_override_scenes():
    (resolved, _p) = _windows([{"id": "a", "scenes": ["act1a"], "start": 2.0, "end": 6.0}])
    assert resolved[0][1] == 2.0
    assert resolved[0][2] == 6.0


def test_windows_clamp_to_the_timeline():
    (resolved, _p) = _windows([{"id": "a", "start": 10.0, "end": 99.0}])
    assert resolved[0][2] == 16.0


# --------------------------------------------------------------------------
# the crossfade mixer


def _tone(seconds: float, value: float = 1.0, rate: int = 1000):
    return np.full((int(seconds * rate), 2), value, dtype=np.float32)


def test_mixer_crossfade_is_equal_power():
    from renderkit.bgm import mix_bgm_tracks

    rate = 1000
    cf = 2.0
    # amplitude 0.8: the blended peak stays under the 0.95 clip guard,
    # so the values below are the raw equal-power maths
    items = [
        {"audio": _tone(12.0, 0.8), "start": 0.0, "volume": 1.0, "fade_in": 0.0, "fade_out": cf},
        {"audio": _tone(8.0, 0.8), "start": 10.0, "volume": 1.0, "fade_in": cf, "fade_out": 0.0},
    ]
    mix = mix_bgm_tracks(items, 18.0, sample_rate=rate)
    assert mix.shape == (18_000, 2)
    # inside track 1 only
    assert np.allclose(mix[3000], 0.8)
    # midpoint of the crossfade: sin^2 + cos^2 = 1 (both at 0.8)
    assert abs(float(mix[11_000, 0]) - 0.8) < 1e-3
    # inside track 2 only
    assert np.allclose(mix[15_000], 0.8)
    # no dip below the equal-power curve anywhere in the blend
    assert float(mix[10_200:11_800, 0].min()) > 0.78


def test_mixer_applies_volume_and_fades():
    from renderkit.bgm import mix_bgm_tracks

    mix = mix_bgm_tracks(
        [{"audio": _tone(4.0, 1.0), "start": 0.0, "volume": 0.5, "fade_in": 1.0, "fade_out": 1.0}],
        4.0,
        sample_rate=1000,
    )
    assert abs(float(mix[0, 0])) < 1e-6  # sin^2(0) = 0
    assert abs(float(mix[3999, 0])) < 1e-6  # cos^2(pi/2) = 0
    assert abs(float(mix[2000, 0]) - 0.5) < 1e-3  # full volume


def test_mixer_clips_peaks():
    from renderkit.bgm import mix_bgm_tracks

    items = [
        {"audio": _tone(4.0, 0.9), "start": 0.0, "volume": 1.0, "fade_in": 0.0, "fade_out": 0.0},
        {"audio": _tone(4.0, 0.9), "start": 1.0, "volume": 1.0, "fade_in": 0.0, "fade_out": 0.0},
    ]
    mix = mix_bgm_tracks(items, 5.0, sample_rate=1000)
    assert float(np.max(np.abs(mix))) <= 0.95 + 1e-6


def test_loop_audio_tiles_short_clips():
    from renderkit.bgm import _loop_audio

    short = _tone(1.0, 0.5, rate=100)
    looped = _loop_audio(short, 350, 100)
    assert looped.shape[0] == 350
    assert abs(float(looped[150, 0]) - 0.5) < 0.06  # still audible mid-gap


# --------------------------------------------------------------------------
# act moods: the emotion model actually driving the music


def test_dominant_act_label_prefers_felt_emotions():
    from renderkit.bgm import dominant_act_label

    assert dominant_act_label([]) == "neutral"
    # pure narration: neutral everywhere, weak non-neutral mass -> stays calm
    flat = [{"label": "neutral", "scores": {"neutral": 0.93, "joy": 0.01}}] * 5
    assert dominant_act_label(flat) == "neutral"
    # an act the model clearly feels: joy carries the sentences
    joyful = [
        {"label": "joy", "scores": {"joy": 0.8, "neutral": 0.1}},
        {"label": "joy", "scores": {"joy": 0.7, "neutral": 0.2}},
        {"label": "neutral", "scores": {"joy": 0.03, "neutral": 0.9}},
    ]
    assert dominant_act_label(joyful) == "joy"
    # argmax says neutral but the runner-up is strong -> promote it
    borderline = [{"label": "neutral", "scores": {"neutral": 0.5, "fear": 0.45}}]
    assert dominant_act_label(borderline) == "fear"
    # mass spread thin over many labels -> neutral keeps the act
    scattered = [{"label": "neutral", "scores": {"neutral": 0.9, **{k: 0.02 for k in ("fear", "joy", "anger")}}}] * 4
    assert dominant_act_label(scattered) == "neutral"


# --------------------------------------------------------------------------
# composition: windows + moods without the model (patched generate_bgm)


def test_compose_bgm_tracks_mixes_acts(monkeypatch, tmp_path):
    import renderkit.bgm as bgm

    calls: list[dict] = []

    def fake_generate_bgm(**kwargs):
        calls.append(kwargs)
        # each act gets a distinct tone so the mix is provably stitched
        idx = len(calls)
        import soundfile as sf

        audio = np.full((int(kwargs["seconds"] * bgm.MIX_RATE), 2), 0.2 * idx, dtype=np.float32)
        sf.write(str(kwargs["out_wav"]), audio, bgm.MIX_RATE, subtype="PCM_16")
        return {"renderer": "test", "tempo": 90 + idx, "key": "C", "instruments": [], "drum_kit": "none"}

    monkeypatch.setattr("bgm.pipeline.generate_bgm", fake_generate_bgm, raising=False)
    monkeypatch.setattr("bgm.remote.ensure_model", lambda *a, **k: None, raising=False)

    project = load_project(
        _base(
            {
                "voice": {"provider": "none"},
                "bgm_tracks": _tracks(
                    {"id": "calm", "scenes": ["act1a", "act1b"], "mood": "caring"},
                    {"id": "tense", "scenes": ["act2a"], "mood": "fear", "crossfade": 2.0},
                    {"id": "win", "scenes": ["act3a"], "mood": "pride"},
                ),
            }
        )
    )
    spans = {"act1a": (0.0, 4.0), "act1b": (4.0, 8.0), "act2a": (8.0, 12.0), "act3a": (12.0, 16.0)}
    out = bgm.compose_bgm_tracks(project, {"available": False}, spans, 16.0, tmp_path)
    assert out is not None
    assert out["mixed"] is True
    assert [t["id"] for t in out["tracks"]] == ["calm", "tense", "win"]
    assert out["tracks"][0]["mood"] == "caring"
    assert out["tracks"][1]["mood"] == "fear"
    # the first act is composed for its window PLUS the 2s crossfade
    assert calls[0]["seconds"] >= 8.0
    # the mix file lands exactly where the join step muxes music from
    import soundfile as sf

    audio, sr = sf.read(out["wav"], always_2d=True)
    assert sr == bgm.MIX_RATE
    assert audio.shape[0] == int(16.0 * bgm.MIX_RATE)
    # act 2's louder tone is audible inside its window
    assert float(np.mean(np.abs(audio[int(9.5 * sr) : int(10.5 * sr)]))) > 0.0


def test_compose_bgm_tracks_uses_act_emotions(monkeypatch, tmp_path):
    import renderkit.bgm as bgm

    seen_moods: list[str] = []

    def fake_generate_bgm(**kwargs):
        seen_moods.append(kwargs.get("emotion"))
        import soundfile as sf

        audio = np.full((int(kwargs["seconds"] * bgm.MIX_RATE), 2), 0.1, dtype=np.float32)
        sf.write(str(kwargs["out_wav"]), audio, bgm.MIX_RATE, subtype="PCM_16")
        return {"renderer": "test", "tempo": 96, "key": "C", "instruments": [], "drum_kit": "none"}

    monkeypatch.setattr("bgm.pipeline.generate_bgm", fake_generate_bgm, raising=False)
    monkeypatch.setattr("bgm.remote.ensure_model", lambda *a, **k: None, raising=False)

    project = load_project(
        _base({"bgm_tracks": _tracks({"id": "felt", "scenes": ["act1a", "act1b"]})})
    )
    spans = {"act1a": (0.0, 4.0), "act1b": (4.0, 8.0)}
    emotions = {
        "available": True,
        "scenes": {
            "act1a": {"arc": ["joy"], "moods": [{"label": "joy", "scores": {"joy": 0.8, "neutral": 0.1}}] * 3},
            "act1b": {"arc": ["joy"], "moods": [{"label": "joy", "scores": {"joy": 0.7, "neutral": 0.2}}] * 2},
        },
    }
    out = bgm.compose_bgm_tracks(project, emotions, spans, 8.0, tmp_path)
    assert out is not None
    assert seen_moods == ["joy"]  # the act's own dominant emotion, not neutral
    assert out["tracks"][0]["mood_source"] == "act emotion"


def test_compose_bgm_tracks_skips_broken_acts(monkeypatch, tmp_path):
    import renderkit.bgm as bgm

    def fake_generate_bgm(**kwargs):
        if "dead" in str(kwargs.get("out_wav")):
            raise RuntimeError("model exploded")
        import soundfile as sf

        audio = np.full((int(kwargs["seconds"] * bgm.MIX_RATE), 2), 0.1, dtype=np.float32)
        sf.write(str(kwargs["out_wav"]), audio, bgm.MIX_RATE, subtype="PCM_16")
        return {"renderer": "test", "tempo": 96, "key": "C", "instruments": [], "drum_kit": "none"}

    monkeypatch.setattr("bgm.pipeline.generate_bgm", fake_generate_bgm, raising=False)
    monkeypatch.setattr("bgm.remote.ensure_model", lambda *a, **k: None, raising=False)

    project = load_project(
        _base(
            {
                "bgm_tracks": _tracks(
                    {"id": "dead", "scenes": ["act1a"]},
                    {"id": "alive", "scenes": ["act2a"], "mood": "relief"},
                )
            }
        )
    )
    spans = {"act1a": (0.0, 4.0), "act2a": (8.0, 12.0)}
    out = bgm.compose_bgm_tracks(project, {"available": False}, spans, 16.0, tmp_path)
    assert out is not None  # the healthy act still renders
    assert out["tracks"][0].get("error")
    assert out["tracks"][1]["mood"] == "relief"


# --------------------------------------------------------------------------
# visibility: the gallery entry proves the emotion layer ran


def test_gallery_entry_carries_emotion_and_bgm_facts():
    from renderkit.gallery import entry_from_meta

    entry = entry_from_meta(
        {
            "id": "v9",
            "title": "v9",
            "orientation": "horizontal",
            "duration": 60.0,
            "created_at": "2026-12-17T00:00:00Z",
            "emotion": {"available": True, "dominant_mix": [{"label": "fear", "count": 9}], "sentences_scored": 21},
            "bgm": {"tracks": [{"id": "t", "mood": "fear", "mood_source": "act emotion"}], "mixed": True},
        },
        poster="media/v9/poster.jpg",
        video_url="media/v9/video.mp4",
        captions_url="",
        srt_url="",
        download_url="media/v9/video.mp4",
    )
    assert entry["emotion"]["available"] is True
    assert entry["emotion"]["sentences_scored"] == 21
    assert entry["bgm"]["mixed"] is True
    assert entry["bgm"]["tracks"][0]["mood"] == "fear"


def test_schema_includes_bgm_tracks():
    import json
    from pathlib import Path

    schema = json.loads(Path("docs/schema/project.schema.json").read_text(encoding="utf-8"))
    props = schema["project"]["properties"]
    assert "bgm_tracks" in props
    defs = schema["project"].get("$defs", schema.get("$defs", {}))
    track_props = defs["BgmTrack"]["properties"]
    for key in ("id", "source", "start", "end", "scenes", "crossfade", "mood", "seed", "params"):
        assert key in track_props, key
    # the two music fields stay mutually exclusive at the engine level too
    assert "music" in props
