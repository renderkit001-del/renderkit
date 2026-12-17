from __future__ import annotations

from pathlib import Path

import pytest

from renderkit.captions import (
    active_word_index,
    build_cues,
    build_scene_cues,
    cue_index_at,
    linear_fallback_cues,
    render_caption_html,
    write_srt,
    write_vtt,
)
from renderkit.spec import Captions, Scene
from renderkit.timeline import SceneTiming


def words(texts, start=0.0, step=0.4):
    out = []
    t = start
    for w in texts:
        out.append({"start": round(t, 3), "end": round(t + step - 0.05, 3), "word": w})
        t += step
    return out


def test_build_cues_groups_by_words_and_chars():
    cfg = Captions(max_words=3, max_chars=42)
    cues = build_cues(words(["One", " two", " three", " four", " five"], step=0.3), cfg.max_words, cfg.max_chars, cfg.min_duration, cfg.gap)
    assert len(cues) == 2
    assert cues[0]["text"].startswith("One two three")
    assert len(cues[0]["words"]) == 3
    assert cues[1]["text"].startswith("four five")


def test_build_cues_min_duration():
    cfg = Captions(min_duration=1.0)
    cues = build_cues(words(["Hi"], step=0.2), 6, 42, cfg.min_duration, cfg.gap)
    assert cues[0]["end"] - cues[0]["start"] >= 0.99


def test_build_cues_no_overlap():
    cfg = Captions(min_duration=1.2, gap=0.05)
    cues = build_cues(words(["a"] * 10, step=0.3), 2, 42, cfg.min_duration, cfg.gap)
    for a, b in zip(cues, cues[1:]):
        assert a["end"] <= b["start"] + 1e-6


def test_cue_index_at():
    cues = [
        {"start": 0.0, "end": 1.0, "text": "a", "words": []},
        {"start": 1.2, "end": 2.0, "text": "b", "words": []},
    ]
    assert cue_index_at(cues, 0.5) == 0
    assert cue_index_at(cues, 1.1) == -1
    assert cue_index_at(cues, 1.5) == 1


def test_active_word_index():
    cue = {"start": 0, "end": 2, "text": "hi there", "words": [
        {"start": 0.0, "end": 0.5, "word": "hi"},
        {"start": 0.6, "end": 1.0, "word": "there"},
    ]}
    assert active_word_index(cue, 0.7) == 1
    assert active_word_index(cue, 1.5) == -1


def test_vtt_and_srt(tmp_path):
    cues = [{"start": 0.0, "end": 1.5, "text": "Hello world", "words": []}]
    vtt = tmp_path / "c.vtt"
    srt = tmp_path / "c.srt"
    write_vtt(cues, vtt)
    write_srt(cues, srt)
    v = vtt.read_text()
    assert v.startswith("WEBVTT")
    assert "00:00:00.000 --> 00:00:01.500" in v
    s = srt.read_text()
    assert "00:00:00,000 --> 00:00:01,500" in s


def test_caption_html_escapes_text():
    cue = {"start": 0, "end": 1, "text": "<b>unsafe</b>", "words": []}
    html = render_caption_html(cue, '<div class="rk-caption">{{text}}</div>')
    assert "<b>unsafe</b>" not in html
    assert "&lt;b&gt;unsafe&lt;/b&gt;" in html


def test_caption_words_spans_and_active_class():
    cue = {"start": 0, "end": 1, "text": "a b", "words": [
        {"start": 0.0, "end": 0.5, "word": "a"},
        {"start": 0.5, "end": 1.0, "word": "b"},
    ]}
    html = render_caption_html(cue, '<div class="rk-caption">{{words}}</div>')
    assert html.count('class="rk-w"') == 2
    assert "data-s=\"0.0\"" in html


def test_linear_fallback_spans_narration():
    cfg = Captions()
    cues = linear_fallback_cues("one two three four five six seven", start=2.0, duration=3.0, cfg=cfg)
    assert cues
    assert cues[0]["start"] >= 2.0
    assert cues[-1]["end"] <= 5.1


def test_build_scene_cues_offsets_by_scene(monkeypatch, tmp_path):
    import numpy as np
    import soundfile as sf

    wav = tmp_path / "s.wav"
    sf.write(str(wav), np.zeros(24000, dtype=np.float32), 24000)
    monkeypatch.setattr("renderkit.captions.transcribe_words", lambda *a, **k: words(["Hello", " world"], start=0.2, step=0.4))
    cfg = Captions()
    scene = Scene(id="s", narration="Hello world")
    timing = SceneTiming(id="s", index=0, start_frame=60, frames=120, duration=2.0, voice_offset=0.1, voice_duration=0.8)
    cues, mode = build_scene_cues(scene, timing, 60, wav, cfg, "base.en")
    assert mode == "whisper"
    assert cues[0]["start"] >= 1.1  # scene start 1s + offset 0.1 + word start 0.2
    assert cues[0]["start"] >= 1.29


def test_build_scene_cues_linear_when_no_audio():
    cfg = Captions(enabled=True)
    scene = Scene(id="s", narration="A B C")
    timing = SceneTiming(id="s", index=0, start_frame=0, frames=120, duration=2.0, voice_offset=0.0, voice_duration=0.0)
    cues, mode = build_scene_cues(scene, timing, 60, None, cfg, "base.en")
    assert mode == "linear"
    assert cues


def test_build_scene_cues_disabled():
    scene = Scene(id="s", narration="Hello")
    timing = SceneTiming(id="s", index=0, start_frame=0, frames=60, duration=1.0)
    cues, mode = build_scene_cues(scene, timing, 60, None, Captions(enabled=False), "base.en")
    assert cues == [] and mode == "disabled"


def test_write_srt_skips_empty_track(tmp_path):
    srt = tmp_path / "captions.srt"
    assert write_srt([], srt) is False
    assert not srt.exists()
    assert write_vtt([], tmp_path / "captions.vtt") is False
    assert not (tmp_path / "captions.vtt").exists()


def test_build_project_cues_writes_no_files_when_captions_disabled(tmp_path):
    from renderkit.captions import build_project_cues
    from renderkit.spec import Project

    project = Project.model_validate(
        {
            "id": "p",
            "title": "t",
            "captions": {"enabled": False},
            "scenes": [{"id": "s", "narration": "Hello there", "duration": 2.0}],
        }
    )
    timing = SceneTiming(id="s", index=0, start_frame=0, frames=120, duration=2.0)
    info = build_project_cues(project, [timing], {}, tmp_path)
    assert info["cues"] == []
    assert not (tmp_path / "captions" / "captions.srt").exists()
    assert not (tmp_path / "captions" / "captions.vtt").exists()


def test_captions_use_the_script_not_the_transcript(tmp_path, monkeypatch):
    """Whisper mishears and, over trailing silence, invents words."""
    from renderkit import captions as caps
    from renderkit.spec import Captions, Scene
    from renderkit.timeline import SceneTiming

    def fake_transcribe(path, model_name="base.en", language=None):
        return [
            {"start": 0.0, "end": 0.3, "word": " from"},
            {"start": 0.3, "end": 0.6, "word": " a"},
            {"start": 0.6, "end": 0.9, "word": " single"},
            {"start": 0.9, "end": 1.2, "word": " block"},
            {"start": 1.2, "end": 1.4, "word": " of"},
            {"start": 1.4, "end": 1.7, "word": " Jason"},
            {"start": 1.7, "end": 2.0, "word": " to"},
            {"start": 2.0, "end": 2.2, "word": " a"},
            {"start": 2.2, "end": 2.5, "word": " finished"},
            {"start": 2.5, "end": 2.8, "word": " film."},
            {"start": 4.0, "end": 5.0, "word": " you"},
        ]

    monkeypatch.setattr(caps, "transcribe_words", fake_transcribe)
    wav = tmp_path / "voice.wav"
    wav.write_bytes(b"RIFF")
    scene = Scene(id="s", narration="from a single block of JSON to a finished film", duration=3)
    timing = SceneTiming(id="s", index=0, start_frame=0, frames=180, duration=3.0, voice_duration=3.0)

    cues, mode = caps.build_scene_cues(scene, timing, 60, wav, Captions(), "base.en")

    text = " ".join(c["text"] for c in cues)
    assert mode == "whisper"
    assert "JSON" in text and "Jason" not in text
    assert "you" not in text.split()
    assert text == scene.narration


def test_aligned_cues_keep_whisper_timing():
    from renderkit.captions import align_script_words

    heard = [
        {"start": 0.0, "end": 0.4, "word": " one"},
        {"start": 0.4, "end": 0.9, "word": " two"},
    ]
    words = align_script_words("one two", heard)
    assert [w["word"] for w in words] == [" one", " two"]
    assert (words[0]["start"], words[1]["end"]) == (0.0, 0.9)


def test_alignment_fills_words_whisper_missed():
    from renderkit.captions import align_script_words

    heard = [
        {"start": 0.0, "end": 0.4, "word": " one"},
        {"start": 1.0, "end": 1.4, "word": " four"},
    ]
    words = align_script_words("one two three four", heard)
    assert "".join(w["word"] for w in words) == " one two three four"
    starts = [w["start"] for w in words]
    assert starts == sorted(starts), "timing must not go backwards"


def test_alignment_rejects_audio_that_does_not_match_the_script():
    from renderkit.captions import align_script_words

    heard = [{"start": 0.0, "end": 0.4, "word": f" other{i}"} for i in range(10)]
    assert align_script_words("one two three", heard) == []


def test_silent_scene_captions_keep_word_spacing():
    from renderkit.captions import linear_fallback_cues
    from renderkit.spec import Captions

    cues = linear_fallback_cues("Every single day you choose.", 0.0, 3.0, Captions())
    assert [c["text"] for c in cues] == ["Every single day you choose."]


def test_example_caption_css_matches_html_template():
    """A captions.css that styles .rk-line must have the wrapper in captions.html.

    Found in the wild (v9 audit): boy-home-vs-gym + motion-showcase styled
    `.rk-line` while their html template was bare `{{words}}`, which expands
    to loose word spans - the pill/font styles never applied and the burned
    captions rendered as tiny unstyled text.
    """
    from pathlib import Path
    from renderkit.spec import load_project
    exs = sorted(Path("examples").glob("*.json"))
    assert exs, "examples missing"
    for p in exs:
        proj = load_project(p)
        cap = proj.captions
        if ".rk-line" in (cap.css or ""):
            assert "rk-line" in (cap.html or ""), (
                f"{p.name}: captions.css styles .rk-line but captions.html "
                "does not contain the wrapper - burned captions render unstyled"
            )
