"""v6 creative-layer tests: beat-sync cue slicing, audio envelope, RKFX, banner safe crop, hover preview."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from renderkit.audiofx import band_envelope, write_band_envelope


# ------------------------------------------------------------------ scene cues
def test_scene_cues_slice_globals_to_scene_local():
    from renderkit.browser import scene_cues

    cues = [
        {"start": 0.0, "end": 1.2, "text": "hello world", "words": [
            {"start": 0.0, "end": 0.5, "word": " hello"},
            {"start": 0.5, "end": 1.2, "word": " world"},
        ]},
        {"start": 3.5, "end": 5.0, "text": "second cue", "words": []},
    ]
    timing = {"start_frame": 120, "frames": 300, "duration": 5.0}  # starts at t=2.0
    out = scene_cues(cues, timing, 60, '<div class="c">{{text}}</div>')
    # only the second cue overlaps the scene window [2.0, 7.0]
    assert len(out) == 1
    assert out[0]["s"] == pytest.approx(1.5, abs=0.01)
    assert out[0]["e"] == pytest.approx(3.0, abs=0.01)
    assert "second cue" in out[0]["m"]
    assert out[0]["text"] == "second cue"


def test_scene_cues_empty_for_no_narration():
    from renderkit.browser import scene_cues

    timing = {"start_frame": 0, "frames": 120, "duration": 2.0}
    assert scene_cues([], timing, 60, "{{text}}") == []


# -------------------------------------------------------------------- audiofx
def test_band_envelope_deterministic_and_shaped(tmp_path):
    sr = 24000
    t = np.arange(0, 3.0, 1 / sr, dtype=np.float32)
    sweep = np.concatenate(
        [
            np.sin(2 * np.pi * 110.0 * t[: sr]),
            np.sin(2 * np.pi * 2200.0 * t[sr : 2 * sr]),
            np.zeros(sr, dtype=np.float32),
        ]
    )
    wav = tmp_path / "tone.wav"
    sf.write(str(wav), sweep, sr, subtype="PCM_16")

    env1 = band_envelope(wav, bands=24, rate=30)
    env2 = band_envelope(wav, bands=24, rate=30)
    assert env1 is not None and env2 is not None
    assert env1["d"] == env2["d"], "analysis must be deterministic"
    assert env1["f"] == 30 and env1["b"] == 24

    rows = np.frombuffer(base64.b64decode(env1["d"]), dtype=np.uint8).reshape(-1, 25)
    assert rows.shape[0] == pytest.approx(90, abs=2)
    # bass dominates in the first third, mids dominate in the second third
    third = rows.shape[0] // 3
    bass_first = rows[:third, 1:9].mean()
    bass_second = rows[third : 2 * third, 1:9].mean()
    mid_first = rows[:third, 9:17].mean()
    mid_second = rows[third : 2 * third, 9:17].mean()
    assert bass_first > bass_second
    assert mid_second > mid_first


def test_write_band_envelope_skips_silence(tmp_path):
    wav = tmp_path / "tiny.wav"
    sf.write(str(wav), np.zeros(256, dtype=np.float32), 24000, subtype="PCM_16")
    out_js = tmp_path / "audio-bands.js"
    assert write_band_envelope(wav, out_js) is False
    assert not out_js.exists()


def test_write_band_envelope_writes_loadable_js(tmp_path):
    sr = 24000
    t = np.arange(0, 1.5, 1 / sr, dtype=np.float32)
    wav = tmp_path / "speech.wav"
    sf.write(str(wav), (np.sin(2 * np.pi * 200 * t) * 0.5).astype(np.float32), sr, subtype="PCM_16")
    out_js = tmp_path / "audio-bands.js"
    assert write_band_envelope(wav, out_js) is True
    text = out_js.read_text(encoding="utf-8")
    assert text.startswith("window.__RK_AUDIO=")
    payload = json.loads(text[len("window.__RK_AUDIO=") : -1])
    assert payload["b"] == 24 and payload["f"] == 30
    base64.b64decode(payload["d"])


# -------------------------------------------------------------------- RKFX JS
def test_rkfx_library_in_browser():
    pytest.importorskip("playwright")
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            browser.close()
    except Exception:  # noqa: BLE001
        pytest.skip("chromium not installed")

    from renderkit.browser import CLOCK_JS, RKFX_JS

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        init = (
            "window.__RK_INIT=" + json.dumps({"fps": 60, "duration": 4, "cues": [], "tr": ""}) + ";"
        )
        page.set_content(f"<html><body><script>{init}{CLOCK_JS}{RKFX_JS}</script></body></html>")
        # easing sanity
        assert page.evaluate("rk.ease('linear', 0.25)") == 0.25
        assert page.evaluate("rk.ease('outCubic', 0)") == 0
        assert page.evaluate("rk.ease('outCubic', 1)") == 1
        # keyframe track with per-segment eases
        v = page.evaluate("rk.track([[0,0],[1,50],[2,100]], 1.5, 'linear')")
        assert v == pytest.approx(75.0, abs=1e-6)
        # spring settles at the target
        s = page.evaluate("rk.spring(3, 0, 1, {frequency: 1.2, damping: 0.55})")
        assert s == pytest.approx(1.0, abs=0.05)
        # deterministic noise
        n1 = page.evaluate("rk.noise(3.7, 42)")
        n2 = page.evaluate("rk.noise(3.7, 42)")
        assert n1 == n2
        # 3D math: perspective projection of the origin is the screen center
        proj = page.evaluate(
            "(() => {"
            "const vp = rk.mat4.mul(rk.mat4.perspective(1.2, 16/9), rk.mat4.translate(0,0,-5));"
            "const p = rk.mat4.project([0,0,0], vp, 320, 180);"
            "return [p.x, p.y, p.visible];"
            "})()"
        )
        assert proj[0] == pytest.approx(160, abs=1e-6)
        assert proj[1] == pytest.approx(90, abs=1e-6)
        assert proj[2] is True
        # 2D bone chain: forearm follows the upper arm
        joints = page.evaluate(
            "(() => {"
            "const bones = [{id:'upper', parent:-1, len:100, rest:0}, {id:'fore', parent:'upper', len:80, rest:0}];"
            "return rk.rig2d(bones, {upper: 30, fore: -10}, 0);"
            "})()"
        )
        upper = next(j for j in joints if j["id"] == "upper")
        fore = next(j for j in joints if j["id"] == "fore")
        assert upper["angle"] == pytest.approx(30.0)
        assert fore["angle"] == pytest.approx(20.0)
        assert fore["x"] == pytest.approx(upper["tx"])
        # 3D bone chain: shin's origin equals the thigh's tip
        chain = page.evaluate(
            "(() => {"
            "const bones = [{id:'thigh', parent:-1, len:180}, {id:'shin', parent:'thigh', len:170}];"
            "return rk.rig3d(bones, {thigh: [0.5, 0, 0], shin: 0}, 0);"
            "})()"
        )
        thigh = next(b for b in chain if b["id"] == "thigh")
        shin = next(b for b in chain if b["id"] == "shin")
        for a, b in zip(shin["pos"], thigh["tip"]):
            assert a == pytest.approx(b, abs=1e-6)
        # cycle guard does not hang
        page.evaluate("rk.rig2d([{id:'a', parent:'b', len:10}, {id:'b', parent:'a', len:10}], {}, 0)")
        browser.close()


# ------------------------------------------------------------- banner exports
def test_banner_safe_crop_and_guides(tmp_path):
    from PIL import Image

    from renderkit.graphics import _banner_guides, _banner_safe_crop, YT_BANNER_SAFE

    src = tmp_path / "banner.png"
    Image.new("RGB", (2560, 1440), (10, 20, 40)).save(src)
    safe = tmp_path / "safe.png"
    sw, sh = _banner_safe_crop(src, safe)
    with Image.open(safe) as im:
        assert im.size == YT_BANNER_SAFE == (sw, sh)
    guides = tmp_path / "guides.png"
    gw, gh = _banner_guides(src, guides)
    assert (gw, gh) == (2560, 1440)
    with Image.open(guides) as im:
        assert im.size == (2560, 1440)


# ------------------------------------------------------------------ hover clip
def test_extract_hover_makes_tiny_preview(tmp_path):
    import subprocess

    from renderkit.encode import extract_hover

    # build a 3s test source
    src = tmp_path / "src.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=640x360:rate=30",
         "-pix_fmt", "yuv420p", str(src)],
        check=True, capture_output=True,
    )
    out = tmp_path / "hover.mp4"
    res = extract_hover(src, out, duration=3.0)
    assert res is not None and out.exists()
    assert out.stat().st_size < 500_000, "hover preview must stay tiny for instant loading"
    info = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(out)],
        check=True, capture_output=True, text=True,
    ).stdout
    streams = json.loads(info)["streams"]
    assert all(s.get("codec_type") != "audio" for s in streams), "hover preview must be muted"


def test_extract_hover_never_raises_on_bad_input(tmp_path):
    from renderkit.encode import extract_hover

    bad = tmp_path / "not-a-video.mp4"
    bad.write_bytes(b"nonsense")
    assert extract_hover(bad, tmp_path / "hover.mp4", duration=3.0) is None


# ------------------------------------------------- concurrent model downloads
def test_download_file_is_concurrency_safe(tmp_path):
    """Two threads requesting the same file at once: one wins, both get a
    complete file, no crash (regression: parallel SFX workers raced the
    shared .part file and the loser died on the final rename)."""
    from concurrent.futures import ThreadPoolExecutor

    from renderkit.config import download_file

    dest = tmp_path / "models" / "big.bin"
    payload = b"x" * (2 * 1024 * 1024)

    class FakeResponse:
        status_code = 200
        headers = {"content-length": str(len(payload))}

        def __init__(self):
            import io

            self._stream = io.BytesIO(payload)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_content(self, chunk_size):
            while True:
                chunk = self._stream.read(chunk_size)
                if not chunk:
                    break
                yield chunk

        def raise_for_status(self):
            return None

    def fake_get(url, stream=True, timeout=None):
        import time

        time.sleep(0.05)  # widen the race window
        return FakeResponse()

    import renderkit.config as cfg

    original_get = cfg.requests.get
    cfg.requests.get = fake_get
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(download_file, "http://test/big.bin", dest, len(payload)) for _ in range(4)]
            results = [f.result() for f in futures]
        assert all(r == dest for r in results)
        assert dest.read_bytes() == payload, "the winner's bytes must be intact"
        assert not dest.with_suffix(dest.suffix + ".part").exists()
    finally:
        cfg.requests.get = original_get
