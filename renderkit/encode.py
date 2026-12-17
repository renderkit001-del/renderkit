"""FFmpeg helpers: frame-stream encoding, segment concat, audio mux, posters."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .config import LOG
from .spec import RenderSettings

FFMPEG = os.environ.get("FFMPEG_BIN", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE_BIN", "ffprobe")


def _run(cmd: list[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd[:6])}...\n{proc.stderr[-800:]}")
    return proc


def probe_video(path: Path) -> dict[str, Any]:
    proc = _run(
        [
            FFPROBE, "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ]
    )
    data = json.loads(proc.stdout or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    num, den = (v.get("r_frame_rate") or "0/1").split("/")
    try:
        fps = float(num) / float(den) if float(den) else 0.0
    except Exception:  # noqa: BLE001
        fps = 0.0
    return {
        "fps": round(fps, 3),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "duration": round(float(data.get("format", {}).get("duration") or 0), 3),
        "size": int(data.get("format", {}).get("size") or os.path.getsize(path)),
        "vcodec": v.get("codec_name"),
        "acodec": a.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
    }


class VideoEncoder:
    """Streams raw PNG/JPEG frames from stdin into an H.264 segment."""

    def __init__(
        self,
        out_path: Path,
        fps: int,
        width: int,
        height: int,
        settings: RenderSettings,
        input_format: str = "png",
        jpeg_quality: int | None = None,
    ):
        self.out_path = out_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(out_path.with_suffix(".log"), "w", encoding="utf-8")
        vcodec = "mjpeg" if input_format == "jpeg" else "png"
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "image2pipe", "-framerate", str(fps), "-c:v", vcodec, "-i", "-",
            "-c:v", "libx264", "-preset", settings.encoder_preset,
            "-crf", str(settings.crf),
            "-maxrate", f"{settings.maxrate_mbps}M",
            "-bufsize", f"{settings.maxrate_mbps * 2}M",
            "-pix_fmt", "yuv420p", "-r", str(fps), "-g", str(fps * 2),
            "-movflags", "+faststart", "-an", str(out_path),
        ]
        LOG.info("encoder start: %s", " ".join(cmd[1:]))
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=self._log)
        self.frames = 0
        self.fps = fps
        self.width = width
        self.height = height

    def write(self, data: bytes) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(data)
        self.frames += 1

    def close(self) -> dict[str, Any]:
        if self.proc.stdin and not self.proc.stdin.closed:
            self.proc.stdin.close()
        code = self.proc.wait(timeout=600)
        self._log.close()
        if code != 0:
            raise RuntimeError(f"ffmpeg encoder failed with code {code} (see {self.out_path}.log)")
        if not self.out_path.exists() or self.out_path.stat().st_size < 1000:
            raise RuntimeError(f"encoder produced no video: {self.out_path}")
        info = probe_video(self.out_path)
        LOG.info("segment done: %s frames=%s %sx%s fps=%s", self.out_path.name, self.frames, info["width"], info["height"], info["fps"])
        return {"frames": self.frames, **info}


def concat_segments(segments: list[Path], out_path: Path, fps: int, settings: RenderSettings) -> Path:
    """Concat identical H.264 segments with -c copy, re-encode fallback."""
    segments = [s for s in segments if s.exists()]
    if not segments:
        raise RuntimeError("no segments to concat")
    list_path = out_path.with_suffix(".txt")
    with open(list_path, "w", encoding="utf-8") as f:
        for s in segments:
            f.write(f"file '{s.resolve()}'\n")
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(list_path),
        "-c", "copy", "-movflags", "+faststart", str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 200:
        LOG.info("segments concatenated: %s", out_path)
        return out_path
    LOG.warning("concat -c copy failed (%s); re-encoding segments", proc.stderr[-200:])
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(list_path),
        "-c:v", "libx264", "-preset", settings.encoder_preset, "-crf", str(settings.crf),
        "-pix_fmt", "yuv420p", "-r", str(fps), "-movflags", "+faststart", str(out_path),
    ]
    _run(cmd, timeout=3600)
    return out_path


def mux_audio(
    video: Path,
    audio: Path | None,
    out_path: Path,
    duration: float,
    music: Path | None = None,
    music_volume: float = 0.12,
    fade_in: float = 1.0,
    fade_out: float = 2.0,
) -> Path:
    """Mux narration (and optional music) under the video, exact duration."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not audio or not Path(audio).exists():
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
               "-t", f"{duration:.3f}", "-c", "copy", "-movflags", "+faststart", str(out_path)]
        _run(cmd, timeout=1800)
        return out_path
    dur = f"{duration:.3f}"
    if music and Path(music).exists():
        fade_out_start = max(0.0, duration - fade_out)
        # [0] is the concatenated VIDEO and carries no audio stream at all
        # (segments are encoded -an), so the graph must bind the narration
        # ([1]) and the music ([2]) - [0:a] never existed and killed every
        # music mux since v5 the moment a project actually set music.
        vf = (
            f"[1:a]anull[a0];"
            f"[2:a]volume={music_volume},afade=t=in:st=0:d={fade_in},"
            f"afade=t=out:st={fade_out_start:.3f}:d={fade_out}[am];"
            f"[a0][am]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
        )
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(video), "-i", str(audio), "-stream_loop", "-1", "-i", str(music),
            "-filter_complex", vf, "-map", "0:v:0", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-t", dur, "-movflags", "+faststart", str(out_path),
        ]
    else:
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(video), "-i", str(audio),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-t", dur, "-movflags", "+faststart", str(out_path),
        ]
    _run(cmd, timeout=1800)
    return out_path


def extract_poster(video: Path, out_path: Path, at_seconds: float = 1.0) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for at in (at_seconds, 0.5, 0.0):
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 200:
            return out_path
    raise RuntimeError("could not extract a poster frame")


def extract_gif(video: Path, out_path: Path, start: float = 1.0, duration: float = 2.0, width: int = 480) -> Path | None:
    """Small preview GIF for gallery cards (optional, keeps cards light)."""
    try:
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{start:.2f}", "-t", f"{duration:.2f}", "-i", str(video),
            "-vf", f"fps=12,scale={width}:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
            str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size < 8_000_000:
            return out_path
    except Exception as e:  # noqa: BLE001
        LOG.warning("gif preview failed: %s", e)
    return None


def extract_hover(
    video: Path,
    out_path: Path,
    duration: float = 6.0,
    width: int = 480,
    start: float = -1.0,
) -> Path | None:
    """Instant-load hover preview: muted, ~30fps, 480px wide, CRF 30.

    The gallery cards play this on hover instead of the full 60fps master, so
    the preview starts in a few hundred milliseconds instead of several
    seconds. Never raises; a missing hover preview simply falls back to the
    poster image in the UI.
    """
    try:
        span = max(1.0, min(6.0, duration))
        at = max(0.0, duration / 10.0) if start < 0 else start
        at = min(at, max(0.0, duration - span))
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{at:.2f}", "-t", f"{span:.2f}", "-i", str(video),
            "-vf", f"fps=30,scale={width}:-2",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 1000:
            LOG.info("hover preview: %s (%.0f KB)", out_path.name, out_path.stat().st_size / 1024)
            return out_path
    except Exception as e:  # noqa: BLE001
        LOG.warning("hover preview failed: %s", e)
    return None
