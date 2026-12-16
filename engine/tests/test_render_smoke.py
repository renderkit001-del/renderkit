"""End-to-end smoke test: browser -> ffmpeg -> join, deterministic output."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("playwright")
pytest.importorskip("faster_whisper")

from renderkit.render import render_full  # noqa: E402

try:  # skip when no browser is installed in the environment
    from playwright.sync_api import sync_playwright

    with sync_playwright() as _p:
        _b = _p.chromium.launch(headless=True)
        _b.close()
    HAS_BROWSER = True
except Exception:  # noqa: BLE001
    HAS_BROWSER = False

pytestmark = pytest.mark.skipif(not HAS_BROWSER, reason="chromium not installed")


def project():
    return {
        "id": "smoke-60fps",
        "title": "Smoke 60fps",
        "width": 320,
        "height": 256,
        "fps": 60,
        "voice": {"provider": "none"},
        "captions": {"enabled": False},
        "scenes": [
            {
                "id": "a",
                "duration": 0.3,
                "html": '<div id="box"></div><div id="t"></div>',
                "css": "#box{position:absolute;left:10px;top:10px;width:40px;height:40px;background:#39c;"
                "animation:move 0.3s linear forwards}@keyframes move{to{transform:translateX(120px)}}"
                "#t{position:absolute;left:10px;bottom:6px;color:#fff;font:14px sans-serif}",
                "js": "document.getElementById('t').textContent='f'+rk.frame;requestAnimationFrame(function loop(){document.getElementById('t').textContent='f'+rk.frame;requestAnimationFrame(loop)});",
            },
            {
                "id": "b",
                "duration": 0.3,
                "html": '<div id="dot"></div>',
                "css": "#dot{position:absolute;width:20px;height:20px;border-radius:50%;background:#f73}",
                "js": "const d=document.getElementById('dot');requestAnimationFrame(function loop(){d.style.left=(Math.sin(rk.t*6)*100+140)+'px';d.style.top='120px';requestAnimationFrame(loop)});",
            },
        ],
    }


def test_render_full_is_60fps_and_deterministic(tmp_path):
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    r1 = render_full(project(), tmp_path / "b1", out1)
    r2 = render_full(project(), tmp_path / "b2", out2)
    assert r1["ok"] is True
    assert r1["fps"] == pytest.approx(60, abs=0.01)
    assert r1["width"] == 320 and r1["height"] == 256
    assert r1["duration"] == pytest.approx(0.6, abs=0.05)
    assert (Path(r1["video"])).exists() and (Path(r1["poster"])).exists()
    # Compare decoded frames, not container bytes: MP4 muxing metadata can
    # differ while every visible frame is identical.
    import subprocess

    def frames(path):
        out = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
            check=True, capture_output=True, text=True,
        ).stdout
        return [line.rsplit(",", 1)[-1] for line in out.splitlines() if line and not line.startswith("#")]

    f1, f2 = frames(Path(r1["video"])), frames(Path(r2["video"]))
    assert len(f1) == len(f2) == 36
    assert f1 == f2, "two renders of the same project must have identical frames"
    meta = json.loads((out1 / "meta.json").read_text())
    assert meta["fps"] == 60
    assert meta["scene_count"] == 2


def test_parallel_chunk_render_matches_sequential_frames(tmp_path):
    """workers=2 must produce the same decoded frames as the sequential path."""
    out_seq = tmp_path / "out-seq"
    out_par = tmp_path / "out-par"
    render_full(project(), tmp_path / "b-seq", out_seq)
    render_full(project(), tmp_path / "b-par", out_par, chunk_workers=2)

    import subprocess

    def frames(path):
        out = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
            check=True, capture_output=True, text=True,
        ).stdout
        return [line.rsplit(",", 1)[-1] for line in out.splitlines() if line and not line.startswith("#")]

    fs, fp = frames(out_seq / "video.mp4"), frames(out_par / "video.mp4")
    assert len(fs) == len(fp) == 36
    assert fs == fp, "parallel chunk rendering must not change any frame"
