"""The built-in WAV synthesiser: MIDI score -> numpy audio.

When fluidsynth (the preferred renderer) is missing the composition still
renders: a compact GM-flavoured additive synth - band-limited sawtooth +
soft square for melodic programs, a noise-based drum kit, ADSR envelopes,
a touch of feedback delay for room, and a gentle master lowpass + limiter.
Designed to sit UNDER narration at music volumes, not to replace a DAW.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100


def _adsr(n: int, a: float = 0.01, d: float = 0.08, s: float = 0.65, r: float = 0.12) -> np.ndarray:
    an, dn, rn = int(a * SR), int(d * SR), int(r * SR)
    an, dn, rn = max(1, an), max(1, dn), max(1, rn)
    n_hold = max(0, n - an - dn - rn)
    env = np.ones(n, dtype=np.float32)
    env[:an] = np.linspace(0, 1, an, dtype=np.float32)
    env[an : an + dn] = np.linspace(1, s, dn, dtype=np.float32)
    env[an + dn : an + dn + n_hold] = s
    env[an + dn + n_hold :] = np.linspace(s, 0, n - an - dn - n_hold, dtype=np.float32)
    return env


def _saw(f0: float, n: int, rng: np.random.RandomState) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, dtype=np.float32)
    k = 1.0
    while f0 * k < SR / 2 - 1000 and k < 24:
        x += (np.sin(2 * np.pi * f0 * k * t) / k).astype(np.float32)
        k += 1.0
    return x / 2.0


def _square(f0: float, n: int, rng: np.random.RandomState) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, dtype=np.float32)
    k = 1.0
    while f0 * k < SR / 2 - 1000 and k < 15:
        x += (np.sin(2 * np.pi * f0 * k * t) / k).astype(np.float32)
        k += 2.0
    return x / 1.4


def _noise(n: int, rng: np.random.RandomState) -> np.ndarray:
    return rng.uniform(-1, 1, n).astype(np.float32)


def _drum(kind: str, n: int, rng: np.random.RandomState) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    if kind in ("kick", "tom"):
        f = 110.0 if kind == "tom" else 58.0
        pitch = f * np.exp(-t * 26)
        x = np.sin(2 * np.pi * np.cumsum(pitch) / SR) * np.exp(-t * 16)
    elif kind == "snare":
        x = (_noise(n, rng) * 0.7 + np.sin(2 * np.pi * 185 * t) * 0.3) * np.exp(-t * 24)
    elif kind in ("hat", "ride"):
        x = _noise(n, rng) * np.exp(-t * (70 if kind == "hat" else 9))
    else:
        x = _noise(n, rng) * np.exp(-t * 30)
    return (x / max(1e-6, float(np.max(np.abs(x))))).astype(np.float32)


# GM program groups -> synth flavour (index // 8)
_GROUP = {
    0: "piano", 1: "piano", 2: "piano", 3: "piano",
    4: "piano", 5: "piano", 6: "piano", 7: "piano",
    8: "saw", 9: "saw", 10: "saw", 11: "saw",
    12: "saw", 13: "saw", 14: "saw", 15: "saw",
    16: "organ", 17: "organ", 18: "organ", 19: "organ",
    24: "guitar", 25: "guitar", 26: "guitar", 27: "guitar",
    28: "guitar", 29: "guitar", 30: "guitar", 31: "guitar",
    32: "bass", 33: "bass", 34: "bass", 35: "bass",
    36: "bass", 37: "bass", 38: "bass", 39: "bass",
    40: "strings", 41: "strings", 42: "strings", 43: "strings",
    44: "strings", 45: "strings", 46: "strings", 47: "strings",
    48: "strings", 49: "strings", 50: "strings", 51: "strings",
    56: "strings", 57: "strings", 58: "strings", 59: "strings",
    60: "strings", 61: "strings", 62: "strings", 63: "strings",
    64: "square", 65: "square", 66: "square", 67: "square",
    72: "square", 73: "square", 74: "square", 75: "square",
    80: "square", 81: "square", 82: "square", 83: "square",
}


def _render_note(freq: float, dur: float, program: int, vel: float, rng: np.random.RandomState) -> np.ndarray:
    n = max(64, int(dur * SR) + int(0.06 * SR))
    flavour = _GROUP.get(program, "piano")
    if flavour == "saw":
        x = _saw(freq, n, rng)
    elif flavour == "square":
        x = _square(freq, n, rng)
    elif flavour == "bass":
        x = _saw(freq / 2, n, rng) * 0.9 + _saw(freq, n, rng) * 0.25
    elif flavour in ("strings", "organ", "guitar"):
        x = (_saw(freq, n, rng) + _saw(freq * 1.004, n, rng)) * 0.5
    else:  # piano-ish: soft saw with a warm sine body
        x = _saw(freq, n, rng) * 0.55 + np.sin(2 * np.pi * freq * np.arange(n) / SR) * 0.45
    env = _adsr(n, a=0.006 if flavour != "organ" else 0.05, d=0.14, s=0.5, r=0.18)
    return (x * env * vel).astype(np.float32)


def render_score(midi_score: list, seconds: float, out_wav: Path, volume: float = 0.85) -> Path:
    """SkyTNT midi score (opus format) -> stereo-ish WAV of exact length."""
    rng = np.random.RandomState(7)
    total = int(max(1.0, seconds) * SR)
    buf = np.zeros(total + SR, dtype=np.float32)
    if not midi_score:
        sf.write(str(out_wav), buf[:total], SR, subtype="PCM_16")
        return out_wav
    ticks_per_beat = midi_score[0]
    event_list: list[tuple] = []
    abs_t = 0
    for track in midi_score[1:]:
        abs_t = 0
        for ev in track:
            abs_t += ev[1]
            event_list.append((abs_t, ev))
    event_list.sort(key=lambda e: e[0])
    tempo = int((60 / 120) * 10**6)
    programs = {c: 0 for c in range(16)}
    active: dict[tuple[int, int], tuple[int, float]] = {}
    for t_tick, ev in event_list:
        t_sec = (t_tick / ticks_per_beat) * (tempo / 1e6)
        idx = int(t_sec * SR)
        if idx >= total + SR:
            break
        name = ev[0]
        if name == "set_tempo":
            tempo = int(ev[4])
        elif name == "patch_change":
            c, p = ev[4], ev[5]
            programs[c] = int(p)
        elif name in ("note_on",) and ev[4] > 0 and idx < total:
            c, p, v = ev[4], ev[5], ev[6] / 127.0
            f0 = 440.0 * 2 ** ((p - 69) / 12)
            key = (c, p)
            prev = active.pop(key, None)
            if prev:
                start_i, vel = prev
                if idx - start_i > 256:
                    note = _render_note(f0, (idx - start_i) / SR, programs.get(c, 0), vel, rng)
                    end = min(total + SR, start_i + len(note))
                    buf[start_i:end] += note[: end - start_i]
            active[key] = (idx, v)
    for (c, p), (start_i, vel) in list(active.items()):
        if start_i < total:
            f0 = 440.0 * 2 ** ((p - 69) / 12)
            note = _render_note(f0, max(0.1, (total - start_i) / SR), programs.get(c, 0), vel, rng)
            end = min(total + SR, start_i + len(note))
            buf[start_i:end] += note[: end - start_i]
    # gentle drum bed on a 4/4 grid keeps the pulse alive even without the kit
    beat = 0.5
    if event_list:
        first_tempo = next((ev[4] for t, ev in event_list if ev[0] == "set_tempo"), None)
        if first_tempo:
            beat = 60.0 / (60.0 * 1e6 / float(first_tempo))
    t_b = 0.0
    i_beat = 0
    while t_b < seconds:
        i_b = int(t_b * SR)
        kind = "kick" if i_beat % 4 == 0 else ("snare" if i_beat % 4 == 2 else "hat")
        if kind == "kick" or i_beat % 2 == 1:
            drum = _drum(kind, int(0.2 * SR), rng) * (0.22 if kind == "kick" else 0.1)
            end = min(len(buf), i_b + len(drum))
            buf[i_b:end] += drum[: end - i_b]
        i_beat += 1
        t_b += beat
    # room: 90ms feedback delay at 22%
    delay = int(0.09 * SR)
    if delay > 0 and delay < total // 2:
        echo = buf[:-delay] * 0.22
        buf[delay:] += echo
    # master lowpass (one-pole), normalise, fades
    alpha = 0.28
    lp = np.empty_like(buf)
    acc = 0.0
    for i in range(0, len(buf), 4096):
        chunk = buf[i : i + 4096]
        out = np.empty_like(chunk)
        for j, s in enumerate(chunk):
            acc += alpha * (s - acc)
            out[j] = acc
        lp[i : i + 4096] = out
    audio = lp[:total] * float(volume)
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak > 1.0:
        audio /= peak * 1.02
    fade = min(int(1.2 * SR), total // 2)
    audio[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
    audio[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    sf.write(str(out_wav), audio.astype(np.float32), SR, subtype="PCM_16")
    return out_wav
