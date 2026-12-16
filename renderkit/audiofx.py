"""Audio-reactivity analysis: turn the mixed narration/SFX track into a small
band envelope the scene runtime can read (``rk.audio`` + ``--rk-a-*`` CSS vars).

Pure numpy, fully deterministic: the same WAV always produces the same
envelope. Output is a tiny JS file in the bundle root::

    window.__RK_AUDIO = {f: <rows/sec>, b: <bands>, d: "<base64 rows>"}

Each row is ``[level, band1..bandB]`` normalized to 0..255 bytes; ``level`` is
the segment RMS and each band is the mean magnitude of a log-spaced frequency
band (60 Hz to 8 kHz), normalized by its own 99th percentile so every band is
comparable. Rows are smoothed with a 3-tap kernel so visuals glide instead of
flickering, and the browser interpolates linearly between rows.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np

from .config import LOG


def band_envelope(wav_path: Path, bands: int = 24, rate: int = 30, window: int = 1024) -> dict | None:
    """Analyze a mono WAV into {f, b, d} rows of 0..255 band values."""
    import soundfile as sf

    audio, sr = sf.read(str(wav_path), dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr <= 0 or audio.size < window * 2:
        return None
    hop = max(1, int(round(sr / rate)))
    n_rows = max(1, (audio.size - window) // hop + 1)
    fmin, fmax = 60.0, min(8000.0, sr / 2 - 1)
    if fmax <= fmin:
        return None
    edges = np.geomspace(fmin, fmax, bands + 1)
    freqs = np.fft.rfftfreq(window, 1 / sr)
    rows = np.zeros((n_rows, bands + 1), dtype=np.float32)
    hann = np.hanning(window).astype(np.float32)
    band_masks = [(freqs >= edges[b]) & (freqs < edges[b + 1]) for b in range(bands)]
    for i in range(n_rows):
        seg = audio[i * hop : i * hop + window]
        if seg.size < window:
            seg = np.pad(seg, (0, window - seg.size))
        rows[i, 0] = float(np.sqrt(np.mean(seg * seg)))
        spec = np.abs(np.fft.rfft(seg * hann))
        for b, mask in enumerate(band_masks):
            if mask.any():
                rows[i, b + 1] = float(np.mean(spec[mask]))

    # Normalize each column by its own 99th percentile: bands stay comparable
    # regardless of where the energy sits in the spectrum.
    for k in range(bands + 1):
        col = rows[:, k]
        peak = float(np.percentile(col, 99)) if col.size else 0.0
        rows[:, k] = np.clip(col / peak, 0.0, 1.0) if peak > 1e-9 else 0.0

    # 3-tap smoothing so reactive motion glides instead of flickering.
    kernel = np.array([0.25, 0.5, 0.25], dtype=np.float32)
    for k in range(bands + 1):
        rows[:, k] = np.convolve(rows[:, k], kernel, mode="same")

    data = (rows * 255).round().astype(np.uint8).tobytes()
    return {"f": rate, "b": bands, "d": base64.b64encode(data).decode("ascii")}


def write_band_envelope(wav_path: Path, out_js: Path, bands: int = 24, rate: int = 30) -> bool:
    """Write bundle/audio-bands.js for the stage pages. Returns False when there
    is no usable audio (silent project) - the file is then removed so stages
    simply run without the audio layer."""
    if not wav_path.exists() or wav_path.stat().st_size < 2048:
        out_js.unlink(missing_ok=True)
        return False
    try:
        env = band_envelope(wav_path, bands=bands, rate=rate)
    except Exception as e:  # noqa: BLE001 - audio reactivity is optional
        LOG.warning("audio envelope analysis failed (%s); continuing without it", e)
        env = None
    if not env:
        out_js.unlink(missing_ok=True)
        return False
    out_js.write_text(
        "window.__RK_AUDIO=" + json.dumps(env, separators=(",", ":")) + ";",
        encoding="utf-8",
    )
    LOG.info(
        "audio envelope: %d bytes -> %s (%d bands x %d rows/sec)",
        len(env["d"]) * 3 // 4,
        out_js.name,
        env["b"],
        env["f"],
    )
    return True
