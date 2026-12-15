from __future__ import annotations

import io
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from renderkit.encode import (
    VideoEncoder,
    concat_segments,
    extract_poster,
    mux_audio,
    probe_video,
)
from renderkit.spec import RenderSettings


def make_video(path: Path, seconds: int = 1, fps: int = 10) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s=64x64:d={seconds}",
         "-r", str(fps), "-frames:v", str(seconds * fps), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )
    return path


def test_video_encoder_streams_png_frames(tmp_path):
    out = tmp_path / "seg.mp4"
    enc = VideoEncoder(out, fps=10, width=64, height=64, settings=RenderSettings(encoder_preset="ultrafast", crf=23))
    img = Image.new("RGB", (64, 64), (30, 90, 200))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    for _ in range(10):
        enc.write(buf.getvalue())
    info = enc.close()
    assert info["frames"] == 10
    assert info["fps"] == pytest.approx(10, abs=0.01)
    assert info["width"] == 64 and info["height"] == 64


def test_concat_two_segments(tmp_path):
    a = make_video(tmp_path / "a.mp4", 1)
    b = make_video(tmp_path / "b.mp4", 1)
    out = concat_segments([a, b], tmp_path / "c.mp4", 10, RenderSettings())
    info = probe_video(out)
    assert info["duration"] == pytest.approx(2.0, abs=0.1)


def test_mux_audio_and_poster(tmp_path):
    video = make_video(tmp_path / "v.mp4", 1)
    import numpy as np
    import soundfile as sf

    wav = tmp_path / "a.wav"
    sf.write(str(wav), (np.sin(np.linspace(0, 440, 24000)) * 0.2).astype("float32"), 24000)
    out = mux_audio(video, wav, tmp_path / "out.mp4", duration=1.0)
    info = probe_video(out)
    assert info["acodec"] == "aac"
    assert info["duration"] == pytest.approx(1.0, abs=0.1)
    poster = extract_poster(out, tmp_path / "p.jpg", at_seconds=0.2)
    assert poster.exists() and poster.stat().st_size > 100
