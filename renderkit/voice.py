"""Kokoro TTS (local ONNX, no API key) and narration audio resolution."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from .config import (
    KOKORO_MODEL_SIZE,
    KOKORO_MODEL_URL,
    KOKORO_VOICES_SIZE,
    KOKORO_VOICES_URL,
    LOG,
    download_file,
    env_first,
    is_url,
    models_dir,
)
from .spec import Project, Scene

KOKORO_SR = 24000
_TTS = None
_TTS_KEY: tuple[str, str] | None = None


def _paths(model_dir: str | None = None) -> tuple[Path, Path]:
    env_model = env_first(("KOKORO_MODEL_PATH", "KOKORO_MODEL"))
    env_voices = env_first(("KOKORO_VOICES_PATH", "KOKORO_VOICES"))
    if model_dir:
        d = Path(model_dir)
        return d / "kokoro-v1.0.onnx", d / "voices-v1.0.bin"
    if env_model and env_voices:
        return Path(env_model), Path(env_voices)
    d = models_dir()
    return d / "kokoro-v1.0.onnx", d / "voices-v1.0.bin"


def ensure_models(model_dir: str | None = None) -> tuple[Path, Path]:
    model, voices = _paths(model_dir)
    if not model.exists() or model.stat().st_size < KOKORO_MODEL_SIZE:
        if model_dir or env_first(("KOKORO_MODEL_PATH", "KOKORO_MODEL")):
            raise FileNotFoundError(f"Kokoro model missing: {model}")
        download_file(KOKORO_MODEL_URL, model, expected_min_size=KOKORO_MODEL_SIZE)
    if not voices.exists() or voices.stat().st_size < KOKORO_VOICES_SIZE:
        if model_dir or env_first(("KOKORO_VOICES_PATH", "KOKORO_VOICES")):
            raise FileNotFoundError(f"Kokoro voices missing: {voices}")
        download_file(KOKORO_VOICES_URL, voices, expected_min_size=KOKORO_VOICES_SIZE)
    return model, voices


def _get_tts(model_dir: str | None = None):
    global _TTS, _TTS_KEY
    model, voices = ensure_models(model_dir)
    key = (str(model), str(voices))
    if _TTS is None or _TTS_KEY != key:
        from kokoro_onnx import Kokoro  # local import: heavy

        LOG.info("loading Kokoro model %s", model)
        _TTS = Kokoro(model_path=str(model), voices_path=str(voices))
        _TTS_KEY = key
    return _TTS


def list_voices(model_dir: str | None = None) -> list[str]:
    return list(_get_tts(model_dir).get_voices())


def _split_long_text(text: str, max_chars: int = 320) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[.!?。！？])\s+", text)
    chunks: list[str] = []
    for s in sentences:
        if len(s) <= max_chars:
            chunks.append(s)
            continue
        words = s.split(" ")
        buf = ""
        for w in words:
            if len(buf) + len(w) + 1 > max_chars and buf:
                chunks.append(buf)
                buf = w
            else:
                buf = f"{buf} {w}".strip()
        if buf:
            chunks.append(buf)
    return [c for c in chunks if c.strip()]


def synthesize(
    text: str,
    out_path: Path,
    voice: str = "af_heart",
    speed: float = 1.0,
    lang: str = "en-us",
    model_dir: str | None = None,
) -> float:
    """Synthesize narration to a 24kHz mono WAV. Returns duration in seconds."""
    tts = _get_tts(model_dir)
    available = set(tts.get_voices())
    if voice not in available:
        raise ValueError(f"unknown Kokoro voice '{voice}'. Example voices: {sorted(available)[:8]}")
    chunks = _split_long_text(text)
    parts: list[np.ndarray] = []
    gap = int(0.12 * KOKORO_SR)
    for i, chunk in enumerate(chunks):
        audio, sr = tts.create(chunk, voice=voice, speed=speed, lang=lang)
        if sr != KOKORO_SR:
            raise RuntimeError(f"Kokoro returned {sr}Hz")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if i:
            parts.append(np.zeros(gap, dtype=np.float32))
        parts.append(audio.astype(np.float32))
    out = np.concatenate(parts) if parts else np.zeros(int(0.3 * KOKORO_SR), dtype=np.float32)
    peak = float(np.max(np.abs(out))) if len(out) else 0.0
    if peak > 1.0:
        out = out / peak
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), out, KOKORO_SR, subtype="PCM_16")
    return len(out) / KOKORO_SR


def silent_wav(duration: float, out_path: Path, sample_rate: int = KOKORO_SR) -> float:
    n = max(1, int(round(duration * sample_rate)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), np.zeros(n, dtype=np.float32), sample_rate, subtype="PCM_16")
    return n / sample_rate


def ffmpeg_to_wav(src: Path | str, out_path: Path, sample_rate: int = KOKORO_SR) -> float:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
        "-ar", str(sample_rate), "-ac", "1", "-c:a", "pcm_s16le", str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg audio conversion failed: {proc.stderr[-500:]}")
    info = sf.info(str(out_path))
    return float(info.frames / info.samplerate)


def resolve_scene_audio(
    project: Project,
    scene: Scene,
    out_dir: Path,
    model_dir: str | None = None,
) -> tuple[Path | None, float, str]:
    """Return (wav_path, duration, source) for a scene's narration.

    source is one of: file, kokoro, none.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    if scene.audio:
        out = out_dir / f"{scene.id}.wav"
        if is_url(scene.audio):
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(scene.audio)[1] or ".mp3")
            tmp.close()
            try:
                subprocess.run(
                    ["curl", "-sSL", "--fail", "-o", tmp.name, scene.audio],
                    check=True,
                    capture_output=True,
                )
                ffmpeg_to_wav(tmp.name, out)
            finally:
                os.unlink(tmp.name)
        else:
            src = Path(scene.audio)
            if not src.exists():
                raise FileNotFoundError(f"scene audio not found: {src}")
            if src.suffix.lower() == ".wav":
                info = sf.info(str(src))
                if info.samplerate == KOKORO_SR and info.channels == 1:
                    shutil.copy2(src, out)
                else:
                    ffmpeg_to_wav(src, out)
            else:
                ffmpeg_to_wav(src, out)
        info = sf.info(str(out))
        return out, float(info.frames / info.samplerate), "file"

    if scene.narration and project.voice.provider == "kokoro":
        out = out_dir / f"{scene.id}.wav"
        dur = synthesize(
            scene.narration,
            out,
            voice=project.voice.voice,
            speed=project.voice.speed,
            lang=project.voice.lang,
            model_dir=project.voice.model_dir or model_dir,
        )
        return out, dur, "kokoro"

    return None, 0.0, "none"
