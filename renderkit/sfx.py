"""Sound effects for the timeline.

Two providers:

- procedural: a deterministic, zero-key sound-design synthesizer (whooshes,
  impacts, risers, rain, wind, drones, chimes, sub drops, glitches...). It runs
  anywhere, including CPU-only GitHub runners, and is the default.
- stable-audio: Stable Audio Open Small / Stable Audio 3 Small SFX via
  ``stable-audio-tools``. These models are gated on Hugging Face: set
  ``HF_TOKEN`` and accept the model license, then set
  ``render.sfx_provider = "stable-audio"``. If the model or token is unavailable,
  RenderKit falls back to procedural so a render never blocks on audio.

All effects are generated at 24kHz mono to match the narration track.
"""
from __future__ import annotations

import hashlib
import math
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from .config import LOG, cache_dir, env_first, ensure_dir
from .spec import Project, RenderSettings, SfxEvent

SR = 24000


def _rng(seed: int | None) -> np.random.Generator:
    return np.random.default_rng(int(seed or 0) & 0xFFFFFFFF)


def _fade(x: np.ndarray, ms: float = 6.0) -> np.ndarray:
    n = max(1, int(SR * ms / 1000))
    if len(x) < 2 * n:
        return x
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    x[:n] *= ramp
    x[-n:] *= ramp[::-1]
    return x


def _env(n: int, attack: float = 0.01, decay: float = 0.2, curve: float = 4.0, sustain: float = 0.0) -> np.ndarray:
    env = np.zeros(n, dtype=np.float32)
    a = min(n, max(1, int(attack * SR)))
    env[:a] = np.linspace(0, 1, a, dtype=np.float32)
    rest = n - a
    if rest > 0:
        t = np.linspace(0, 1, rest, dtype=np.float32)
        env[a:] = (sustain + (1 - sustain) * np.exp(-curve * t)) * (1 - t * 0.15)
    return env


def _lowpass(x: np.ndarray, cutoff: float, sr: int = SR) -> np.ndarray:
    a = 1.0 - math.exp(-2.0 * math.pi * max(10.0, cutoff) / sr)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += a * (x[i] - acc)
        y[i] = acc
    return y


def _highpass(x: np.ndarray, cutoff: float, sr: int = SR) -> np.ndarray:
    return x - _lowpass(x, cutoff, sr)


def _sweep_lowpass(x: np.ndarray, f0: float, f1: float, sr: int = SR) -> np.ndarray:
    n = len(x)
    freqs = np.geomspace(max(10.0, f0), max(20.0, f1), n, dtype=np.float32)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(n):
        a = 1.0 - math.exp(-2.0 * math.pi * float(freqs[i]) / sr)
        acc += a * (x[i] - acc)
        y[i] = acc
    return y


def _sine_sweep(n: int, f0: float, f1: float, sr: int = SR) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / sr
    freqs = np.geomspace(max(5.0, f0), max(5.0, f1), n, dtype=np.float32)
    phase = 2 * np.pi * np.cumsum(freqs) / sr
    return np.sin(phase).astype(np.float32)


def _reverb(x: np.ndarray, mix: float = 0.18, decay: float = 0.45) -> np.ndarray:
    out = x.copy()
    for k in range(1, 7):
        d = int((0.021 + k * 0.011) * SR)
        if d >= len(x):
            break
        out[d:] += x[:-d] * (decay ** k)
    return (1 - mix) * x + mix * out


def _noise(n: int, rng: np.random.Generator) -> np.ndarray:
    return rng.normal(0, 1, n).astype(np.float32)


def _whoosh(n: int, rng: np.random.Generator) -> np.ndarray:
    noise = _noise(n, rng)
    airy = _sweep_lowpass(noise, 300, 9000)
    airy = _highpass(airy, 180)
    body = _sweep_lowpass(noise, 120, 1200)
    env = _env(n, attack=0.04, decay=0.4, curve=2.2)
    swell = np.clip(np.sin(np.linspace(0, math.pi, n, dtype=np.float32)), 0, 1) ** 0.7
    out = airy * 0.7 * swell + body * 0.55 * env
    rumble = _sine_sweep(n, 55, 35) * 0.12 * env
    return _fade((out + rumble).astype(np.float32))


def _impact(n: int, rng: np.random.Generator) -> np.ndarray:
    low = _sine_sweep(n, 95, 28) * _env(n, attack=0.002, decay=0.35, curve=5.5)
    burst = _highpass(_noise(n, rng), 700) * _env(n, attack=0.001, decay=0.08, curve=9.0) * 0.6
    tail = _lowpass(_noise(n, rng), 500) * _env(n, attack=0.01, decay=0.5, curve=3.0) * 0.25
    click = np.zeros(n, dtype=np.float32)
    click[: int(0.004 * SR)] = rng.normal(0, 0.8, int(0.004 * SR))
    out = low * 0.95 + burst + tail + click
    return _fade(_reverb(out, 0.22, 0.4))


def _riser(n: int, rng: np.random.Generator) -> np.ndarray:
    noise = _noise(n, rng)
    opened = _sweep_lowpass(noise, 180, 9000)
    env = np.linspace(0.05, 1.0, n, dtype=np.float32) ** 1.6
    tone = _sine_sweep(n, 90, 1200) * 0.18 * env
    out = opened * 0.7 * env + tone
    # final transient
    tail = min(n, int(0.12 * SR))
    out[-tail:] += _highpass(_noise(tail, rng), 1000) * np.linspace(0.8, 0, tail) * 0.7
    return _fade(out)


def _click(n: int, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    k = min(n, int(0.006 * SR))
    out[:k] = rng.normal(0, 0.9, k)
    out = _highpass(out, 1200)
    return _fade(out, 2)


def _boom(n: int, rng: np.random.Generator) -> np.ndarray:
    low = _sine_sweep(n, 70, 24) * _env(n, attack=0.003, decay=0.8, curve=3.2)
    sub = _sine_sweep(n, 42, 22) * _env(n, attack=0.01, decay=1.0, curve=2.0) * 0.5
    tail = _lowpass(_noise(n, rng), 260) * _env(n, attack=0.02, decay=0.7, curve=2.5) * 0.2
    return _fade(_reverb(low + sub + tail, 0.25, 0.55))


def _rain(n: int, rng: np.random.Generator) -> np.ndarray:
    hiss = _highpass(_noise(n, rng), 1800) * 0.25
    hiss = _lowpass(hiss, 9000)
    droplets = np.zeros(n, dtype=np.float32)
    for _ in range(max(4, int(n / SR * 18))):
        pos = int(rng.integers(0, max(1, n - 200)))
        f = float(rng.uniform(900, 2600))
        k = min(220, n - pos)
        t = np.arange(k, dtype=np.float32) / SR
        droplets[pos : pos + k] += np.sin(2 * np.pi * f * t) * np.exp(-t * 45) * 0.18
    out = hiss + droplets
    return _fade(out, 10)


def _wind(n: int, rng: np.random.Generator) -> np.ndarray:
    base = _lowpass(_noise(n, rng), 700)
    mod = 0.55 + 0.45 * np.sin(np.linspace(0, 2 * math.pi * 0.7, n, dtype=np.float32))
    high = _highpass(_noise(n, rng), 2500) * 0.05
    return _fade((base * mod + high).astype(np.float32), 20)


def _drone(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    out = np.zeros(n, dtype=np.float32)
    for f, a in ((55, 0.35), (55.7, 0.28), (110, 0.18), (164.8, 0.08), (220, 0.04)):
        out += np.sin(2 * np.pi * f * t + float(rng.uniform(0, 6))) * a
    out += _lowpass(_noise(n, rng), 300) * 0.08
    swell = np.clip(np.sin(np.linspace(0, math.pi, n, dtype=np.float32)), 0, 1) ** 0.5
    return _fade((out * swell).astype(np.float32), 40)


def _chime(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    out = np.zeros(n, dtype=np.float32)
    base = float(rng.choice([523.25, 659.25, 783.99, 1046.5]))
    for i, ratio in enumerate((1.0, 2.01, 2.98, 4.07)):
        out += np.sin(2 * np.pi * base * ratio * t) * np.exp(-t * (2.2 + i * 1.1)) / (i + 1)
    strike = _highpass(_noise(min(n, int(0.02 * SR)), rng), 3000) * 0.15
    out[: len(strike)] += strike
    return _fade(_reverb(out, 0.3, 0.5))


def _sub_drop(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    sweep = _sine_sweep(n, 85, 24) * _env(n, attack=0.01, decay=0.7, curve=2.2)
    out = np.tanh(sweep * 1.8) * 0.85
    out += _sine_sweep(n, 45, 20) * 0.2
    return _fade(_reverb(out, 0.2, 0.5))


def _glitch(n: int, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    pos = 0
    while pos < n:
        seg = int(rng.integers(int(0.01 * SR), int(0.09 * SR)))
        seg = min(seg, n - pos)
        block = rng.normal(0, 0.5, seg).astype(np.float32)
        # bitcrush-ish
        block = np.round(block * 6) / 6
        out[pos : pos + seg] = block * (0.4 if rng.random() < 0.5 else 0.8)
        pos += seg + int(rng.integers(0, int(0.05 * SR)))
    return _fade(_highpass(out, 300))


def _heartbeat(n: int, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    for start, amp in ((0.0, 1.0), (0.32, 0.7)):
        pos = int(start * SR)
        k = min(n - pos, int(0.28 * SR))
        if k <= 0:
            continue
        t = np.arange(k, dtype=np.float32) / SR
        out[pos : pos + k] += np.sin(2 * np.pi * 55 * t) * np.exp(-t * 12) * amp
    out += _lowpass(_noise(n, rng), 200) * 0.05
    return _fade(out)


def _paper(n: int, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    for _ in range(max(6, int(n / SR * 40))):
        pos = int(rng.integers(0, max(1, n - 120)))
        k = min(120, n - pos)
        out[pos : pos + k] += _highpass(rng.normal(0, 0.5, k).astype(np.float32), 1200) * np.linspace(1, 0, k)
    out += _highpass(_noise(n, rng), 1800) * 0.08
    return _fade(out, 8)


def _door(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    creak = np.sin(2 * np.pi * (180 + 25 * np.sin(t * 9)) * t) * 0.12
    creak *= _env(n, attack=0.08, decay=0.3, curve=1.8)
    thud = _sine_sweep(n, 80, 35) * _env(n, attack=0.002, decay=0.2, curve=6) * 0.6
    return _fade(creak + thud + _lowpass(_noise(n, rng), 400) * 0.05)


def _cinematic(n: int, rng: np.random.Generator) -> np.ndarray:
    w = _whoosh(n, rng) * 0.8
    i = _impact(n, rng) * 0.9
    out = w * 0.7 + i * 0.8
    return _fade(_reverb(out, 0.25, 0.45))


SYNTHS = {
    "impact": _impact,
    "boom": _boom,
    "whoosh": _whoosh,
    "riser": _riser,
    "click": _click,
    "rain": _rain,
    "water": _rain,
    "wind": _wind,
    "drone": _drone,
    "chime": _chime,
    "bell": _chime,
    "sub": _sub_drop,
    "drop": _sub_drop,
    "glitch": _glitch,
    "heartbeat": _heartbeat,
    "paper": _paper,
    "door": _door,
}

KEYWORDS = [
    (("impact", "hit", "smash", "punch", "kick", "slam"), "impact"),
    (("boom", "explosion", "blast"), "boom"),
    (("whoosh", "swish", "swipe", "transition", "swoosh"), "whoosh"),
    (("riser", "build", "rise", "sweep up"), "riser"),
    (("click", "tick", "ui", "button"), "click"),
    (("rain", "water", "droplet", "storm"), "rain"),
    (("wind", "breeze", "air"), "wind"),
    (("drone", "ambient", "pad", "atmosphere"), "drone"),
    (("chime", "bell", "sparkle", "ding"), "chime"),
    (("sub", "drop", "808", "bass drop"), "sub"),
    (("glitch", "digital", "static"), "glitch"),
    (("heartbeat", "heart", "pulse"), "heartbeat"),
    (("paper", "crinkle", "page"), "paper"),
    (("door", "creak", "gate"), "door"),
]


def _select_synth(prompt: str) -> str:
    p = prompt.lower()
    for words, key in KEYWORDS:
        if any(w in p for w in words):
            return key
    return "cinematic"


def synth_procedural(prompt: str, duration: float, out_path: Path, seed: int | None = None) -> Path:
    n = max(1, int(round(duration * SR)))
    rng = _rng(seed if seed is not None else int(hashlib.sha1(prompt.encode()).hexdigest()[:8], 16))
    key = _select_synth(prompt)
    if key == "cinematic":
        out = _cinematic(n, rng)
    else:
        out = SYNTHS[key](n, rng)
    peak = float(np.max(np.abs(out))) if len(out) else 0.0
    if peak > 0:
        out = out / peak * 0.95
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), out.astype(np.float32), SR, subtype="PCM_16")
    return out_path


def _stable_audio(prompt: str, duration: float, out_path: Path, steps: int, model: str, seed: int | None) -> Path:
    if not env_first(("HF_TOKEN", "HUGGING_FACE_TOKEN", "HUGGINGFACE_TOKEN")):
        raise RuntimeError("HF_TOKEN is not set; Stable Audio models are gated on Hugging Face")
    import torch
    import torchaudio
    from einops import rearrange
    from stable_audio_tools import get_pretrained_model
    from stable_audio_tools.inference.generation import generate_diffusion_cond

    torch.manual_seed(int(seed or 0))
    audio_model, model_config = get_pretrained_model(model)
    sample_rate = int(model_config["sample_rate"])
    sample_size = int(model_config["sample_size"])
    audio_model = audio_model.to("cpu")
    conditioning = [{"prompt": prompt, "seconds_start": 0, "seconds_total": max(0.25, min(11.0, duration))}]
    output = generate_diffusion_cond(
        audio_model,
        steps=steps,
        cfg_scale=1.0,
        conditioning=conditioning,
        sample_size=sample_size,
        sampler_type="pingpong",
        device="cpu",
    )
    output = rearrange(output, "b d n -> d (b n)")
    output = output.to(torch.float32).div(torch.max(torch.abs(output))).clamp(-1, 1).mul(32767).to(torch.int16).cpu()
    tmp = out_path.with_suffix(".stable.wav")
    torchaudio.save(str(tmp), output, sample_rate)
    # Convert to 24kHz mono and trim/pad to the requested duration.
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-ar", str(SR), "-ac", "1", str(out_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    tmp.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg SFX conversion failed: {proc.stderr[-300:]}")
    data, sr = sf.read(str(out_path), dtype="float32", always_2d=False)
    want = int(round(duration * SR))
    if len(data) > want:
        data = data[:want]
    elif len(data) < want:
        data = np.pad(data, (0, want - len(data)))
    sf.write(str(out_path), data, SR, subtype="PCM_16")
    return out_path


def generate_sfx(
    event: SfxEvent,
    settings: RenderSettings,
    out_dir: Path,
    *,
    cache: bool = True,
) -> tuple[Path, float]:
    provider = event.provider
    if provider == "auto":
        provider = settings.sfx_provider
    out_path = ensure_dir(out_dir) / f"{event.name}.wav"
    key = hashlib.sha1(
        "|".join([provider, settings.sfx_model, str(settings.sfx_steps), event.prompt, str(event.duration), str(event.seed)])
        .encode("utf-8")
    ).hexdigest()
    cache_path = cache_dir() / "sfx" / f"{key}.wav"
    if cache and cache_path.exists() and cache_path.stat().st_size > 100:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(cache_path.read_bytes())
        return out_path, event.duration

    if provider == "stable-audio":
        try:
            _stable_audio(event.prompt, event.duration, out_path, event.steps or settings.sfx_steps, settings.sfx_model, event.seed)
            if cache:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(out_path.read_bytes())
            return out_path, event.duration
        except Exception as e:  # noqa: BLE001
            LOG.warning("Stable Audio SFX failed (%s); using procedural synthesis", e)
    synth_procedural(event.prompt, event.duration, out_path, event.seed)
    if cache:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(out_path.read_bytes())
    return out_path, event.duration


def generate_project_sfx(project: Project, bundle: Path) -> dict[str, tuple[Path, float]]:
    out_dir = bundle / "audio" / "sfx"
    result: dict[str, tuple[Path, float]] = {}
    for event in project.sfx:
        path, dur = generate_sfx(event, project.render, out_dir)
        result[event.name] = (path, dur)
        LOG.info("sfx %s: %s %.2fs", event.name, path.name, dur)
    return result


def mix_into_track(track: np.ndarray, events: list[SfxEvent], files: dict[str, tuple[Path, float]], sample_rate: int = SR) -> np.ndarray:
    if not events or not files:
        return track
    out = track.astype(np.float32).copy()
    for event in events:
        if event.name not in files:
            continue
        path, _ = files[event.name]
        audio, sr = sf.read(str(path), dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != sample_rate:
            # simple linear resample (24k vs 24k in practice)
            xold = np.linspace(0, 1, len(audio), dtype=np.float32)
            xnew = np.linspace(0, 1, int(len(audio) * sample_rate / sr), dtype=np.float32)
            audio = np.interp(xnew, xold, audio).astype(np.float32)
        start = int(round(event.start * sample_rate))
        end = min(len(out), start + len(audio))
        if end > start:
            out[start:end] += audio[: end - start] * event.volume
    peak = float(np.max(np.abs(out))) if len(out) else 0.0
    if peak > 1.0:
        out = out / peak * 0.95
    return out
