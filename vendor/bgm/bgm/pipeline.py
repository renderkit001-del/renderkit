"""The deterministic AI BGM pipeline: 28-emotion conditioning -> midi-model
-> MIDI -> WAV (fluidsynth CLI, pure-numpy fallback synth).

Design mirrors the v8 host contract exactly (renderkit/bgm.py imports):

    from bgm.pipeline import generate_bgm
    generate_bgm(emotion="pride", seed=12, seconds=30.0, out_wav=p,
                 volume=0.9, model_dir=d, quiet=True)
    generate_bgm(params={"tempo": 96, "key": "Am", ...}, ...)
    generate_bgm(emotions=["curiosity", "realization", "admiration"], ...)

The 28 moods each carry a full composition brief (tempo, key, instruments,
drum kit, sampling temperature) - every knob is also overridable through
``params``. Composition is deterministic per (seed, brief, seconds).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from .midi import Number2patch  # vendored SkyTNT MIDI.py

# GM drum kits in the tokenizer's vocabulary
DRUM_KITS = {"None", "Standard", "Room", "Power", "Electric", "TR-808", "Jazz"}

# The composition brief per go_emotion label: (bpm, key, instruments, drum_kit, temp)
MOOD_BRIEFS: dict[str, dict[str, Any]] = {
    "admiration":      {"tempo": 84,  "key": "C",   "instruments": ["Acoustic Grand", "String Ensemble 1"], "drum_kit": "Standard", "temp": 0.95},
    "amusement":       {"tempo": 116, "key": "C",   "instruments": ["Bright Acoustic", "Pizzicato Strings"], "drum_kit": "Standard", "temp": 1.05},
    "anger":          {"tempo": 140, "key": "Dm",  "instruments": ["Distortion Guitar", "Synth Bass 1"], "drum_kit": "Power", "temp": 1.10},
    "annoyance":      {"tempo": 108, "key": "Em",  "instruments": ["Electric Piano 1", "Synth Bass 1"], "drum_kit": "Standard", "temp": 1.00},
    "approval":        {"tempo": 96,  "key": "G",   "instruments": ["Acoustic Grand", "String Ensemble 1"], "drum_kit": "Standard", "temp": 0.95},
    "caring":          {"tempo": 72,  "key": "F",   "instruments": ["Acoustic Grand", "Pad 3 (polysynth)"], "drum_kit": "None", "temp": 0.92},
    "confusion":       {"tempo": 92,  "key": "Bb",  "instruments": ["Electric Piano 2", "Synth Bass 2"], "drum_kit": "Electric", "temp": 1.05},
    "curiosity":       {"tempo": 104, "key": "Am",  "instruments": ["Electric Piano 1", "Pizzicato Strings"], "drum_kit": "Room", "temp": 1.00},
    "desire":          {"tempo": 100, "key": "F#m", "instruments": ["Electric Guitar(jazz)", "Synth Bass 1"], "drum_kit": "Room", "temp": 0.98},
    "disappointment": {"tempo": 76,  "key": "Dm",  "instruments": ["Acoustic Grand", "String Ensemble 2"], "drum_kit": "None", "temp": 0.90},
    "disapproval":     {"tempo": 96,  "key": "Gm",  "instruments": ["Electric Piano 2", "Synth Bass 2"], "drum_kit": "Standard", "temp": 0.98},
    "disgust":          {"tempo": 104, "key": "Dm",  "instruments": ["Distortion Guitar", "Electric Bass(finger)"], "drum_kit": "Standard", "temp": 1.05},
    "embarrassment":   {"tempo": 100, "key": "Cm",  "instruments": ["Electric Piano 2", "Synth Bass 2"], "drum_kit": "Electric", "temp": 1.00},
    "excitement":      {"tempo": 128, "key": "E",   "instruments": ["Lead 1 (square)", "Synth Bass 1"], "drum_kit": "Power", "temp": 1.08},
    "fear":             {"tempo": 132, "key": "C#m", "instruments": ["String Ensemble 2", "Synth Bass 2"], "drum_kit": "Standard", "temp": 1.08},
    "gratitude":       {"tempo": 80,  "key": "F",   "instruments": ["Acoustic Grand", "Pad 2 (warm)"], "drum_kit": "None", "temp": 0.92},
    "grief":            {"tempo": 60,  "key": "Dm",  "instruments": ["Acoustic Grand", "String Ensemble 2"], "drum_kit": "None", "temp": 0.88},
    "joy":              {"tempo": 124, "key": "C",   "instruments": ["Bright Acoustic", "Flute"], "drum_kit": "Standard", "temp": 1.05},
    "love":             {"tempo": 76,  "key": "A",   "instruments": ["Acoustic Grand", "Pad 2 (warm)"], "drum_kit": "None", "temp": 0.90},
    "nervousness":     {"tempo": 120, "key": "Em",  "instruments": ["Lead 2 (sawtooth)", "Synth Bass 2"], "drum_kit": "Electric", "temp": 1.05},
    "optimism":        {"tempo": 112, "key": "G",   "instruments": ["Bright Acoustic", "String Ensemble 1"], "drum_kit": "Standard", "temp": 1.00},
    "pride":            {"tempo": 106, "key": "D",   "instruments": ["Brass Section", "Synth Bass 1"], "drum_kit": "Power", "temp": 1.00},
    "realization":     {"tempo": 108, "key": "Am",  "instruments": ["Electric Piano 1", "String Ensemble 1"], "drum_kit": "Room", "temp": 0.98},
    "relief":           {"tempo": 84,  "key": "C",   "instruments": ["Acoustic Grand", "Pad 2 (warm)"], "drum_kit": "None", "temp": 0.92},
    "remorse":          {"tempo": 70,  "key": "Gm",  "instruments": ["Acoustic Grand", "String Ensemble 2"], "drum_kit": "None", "temp": 0.90},
    "sadness":          {"tempo": 68,  "key": "Dm",  "instruments": ["Acoustic Grand", "String Ensemble 2"], "drum_kit": "None", "temp": 0.88},
    "surprise":         {"tempo": 122, "key": "Bm",  "instruments": ["Muted Trumpet", "Synth Bass 1"], "drum_kit": "Electric", "temp": 1.05},
    "neutral":          {"tempo": 100, "key": "C",   "instruments": ["Acoustic Grand", "Electric Bass(finger)"], "drum_kit": "Standard", "temp": 0.95},
}

KEY_SF = ["C♭", "A♭m", "G♭", "E♭m", "D♭", "B♭m", "A♭", "Fm", "E♭", "Cm", "B♭", "Gm",
          "F", "Dm", "C", "Am", "G", "Em", "D", "Bm", "A", "F♯m", "E", "C♯m",
          "B", "G♯m", "F♯", "D♯m", "C♯", "A♯m"]

_model: Any = None  # released by setting to None (renderkit contract)


def _key_index(key: str) -> int:
    """'Am' -> the gradio-style key index (1-based into KEY_SF)."""
    k = str(key or "C").strip()
    if k in KEY_SF:
        return KEY_SF.index(k) + 1
    raise ValueError(f"unknown key '{k}'; use one of {', '.join(KEY_SF)}")


def _brief(emotion: str | None, emotions: list[str] | None, params: dict[str, Any] | None) -> dict[str, Any]:
    """Merge mood brief(s) + direct params into the final conditioning."""
    from .labels28 import mood_of

    base = dict(MOOD_BRIEFS["neutral"])
    if emotions:
        # follow the arc: the DOMINANT feeling wins, cooler moods slow it
        energies = []
        for lab in emotions:
            m = mood_of(str(lab))
            energies.append(float(m.get("energy", 0.4)))
            brief = MOOD_BRIEFS.get(str(lab))
            if brief:
                base = dict(brief)
                break
        if energies:
            base["temp"] = float(base.get("temp", 0.95)) + 0.05 * (float(np.mean(energies)) - 0.5)
    if emotion:
        lab = str(emotion).strip()
        if lab in MOOD_BRIEFS:
            base = dict(MOOD_BRIEFS[lab])
        else:
            from .labels28 import mood_of

            hue = mood_of(lab)["hue"]
            briefs = sorted(MOOD_BRIEFS.items(), key=lambda kv: abs(mood_of(kv[0])["hue"] - hue))
            base = dict(MOOD_BRIEFS[briefs[0][0]])
    if params:
        for k, v in params.items():
            if k in ("tempo", "bpm") and v:
                base["tempo"] = int(v)
            elif k == "key" and v:
                base["key"] = str(v)
            elif k == "time_sig" and v:
                base["time_sig"] = str(v)
            elif k == "instruments" and v:
                base["instruments"] = list(v)
            elif k == "drum_kit" and v:
                kit = str(v)
                base["drum_kit"] = kit if kit in DRUM_KITS else "Standard"
            elif k == "temp" and v is not None:
                base["temp"] = float(v)
            elif k == "top_p" and v is not None:
                base["top_p"] = float(v)
            elif k == "top_k" and v is not None:
                base["top_k"] = int(v)
    base.setdefault("time_sig", "4/4")
    base.setdefault("top_p", 0.98)
    base.setdefault("top_k", 20)
    base["tempo"] = int(max(40, min(200, int(base["tempo"]))))
    base["temp"] = float(max(0.5, min(1.5, float(base.get("temp", 0.95)))))
    base["top_p"] = float(max(0.5, min(1.0, float(base["top_p"]))))
    base["top_k"] = int(max(1, min(80, int(base["top_k"]))))
    # validate instruments against GM names (fuzzy: agents write GM spec
    # names, MIDI.py ships short names - "Acoustic Grand" and
    # "Electric Bass(finger)" must both resolve)
    import difflib

    gm = list(Number2patch.values())
    norm = {g.replace(" ", "").replace("(", ""): g for g in gm}
    valid = []
    for name in list(base.get("instruments") or [])[:6]:
        key = str(name).replace(" ", "").replace("(", "")
        if name in gm:
            valid.append(name)
        elif key in norm:
            valid.append(norm[key])
        else:
            close = difflib.get_close_matches(str(name), gm, n=1)
            valid.append(close[0] if close else "Acoustic Grand")
    base["instruments"] = valid or ["Acoustic Grand"]
    return base


def _build_prompt(tokenizer: Any, brief: dict[str, Any]) -> tuple[np.ndarray, bool, list[int]]:
    """The parameter prompt: time sig, key, tempo, patch changes (v2 events)."""
    mid = [[tokenizer.bos_id] + [tokenizer.pad_id] * (tokenizer.max_token_seq - 1)]
    nn, dd = (4, 2)
    ts = str(brief.get("time_sig") or "4/4")
    if "/" in ts:
        try:
            a, b = ts.split("/")
            nn = int(a)
            dd = {2: 1, 4: 2, 8: 3}[int(b)]
        except Exception:  # noqa: BLE001
            nn, dd = 4, 2
    mid.append(tokenizer.event2tokens(["time_signature", 0, 0, 0, nn - 1, dd - 1]))
    ki = _key_index(brief.get("key") or "C")
    key_sf = ki // 2 - 7
    key_mi = ki % 2
    mid.append(tokenizer.event2tokens(["key_signature", 0, 0, 0, key_sf + 7, key_mi]))
    mid.append(tokenizer.event2tokens(["set_tempo", 0, 0, 0, brief["tempo"]]))
    patch2number = {v: k for k, v in Number2patch.items()}
    patches: dict[int, int] = {}
    i = 0
    for instr in brief["instruments"]:
        patches[i] = patch2number[instr]
        i = (i + 1) if i != 8 else 10
    kit = str(brief.get("drum_kit") or "None")
    if kit != "None":
        number2drum_kits = {-1: "None", 0: "Standard", 8: "Room", 16: "Power", 24: "Electric", 25: "TR-808", 32: "Jazz",
                            40: "Orchestra", 48: "SFX"}
        patches[9] = {v: k for k, v in number2drum_kits.items()}.get(kit, 0)
    for ci, (c, p) in enumerate(patches.items()):
        mid.append(tokenizer.event2tokens(["patch_change", 0, 0, ci + 1, c, p]))
    disable_patch_change = bool(brief["instruments"]) or kit != "None"
    disable_channels = [i for i in range(16) if i not in patches] if disable_patch_change else None
    return np.asarray(mid, dtype=np.int64), disable_patch_change, disable_channels


def _render_wav(midi_score: list, seconds: float, out_wav: Path, model_dir: Path, quiet: bool) -> str:
    """MIDI score -> WAV via fluidsynth CLI, else the numpy fallback synth."""
    from .midi import score2midi
    from .synth import render_score

    with tempfile.TemporaryDirectory() as td:
        mid_path = Path(td) / "composition.mid"
        mid_path.write_bytes(score2midi(midi_score))
        fs = shutil.which("fluidsynth")
        sf = model_dir / "soundfont.sf2"
        if fs and sf.exists():
            cmd = [fs, "-ni", "-g", "0.8", "-r", "44100", "-F", str(out_wav), str(sf), str(mid_path)]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if proc.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 1000:
                _fit_wav(out_wav, seconds)
                return "fluidsynth"
        if not quiet:
            print("bgm render: fluidsynth unavailable; using the built-in synth")
        render_score(midi_score, seconds, out_wav)
        return "builtin-synth"


def _fit_wav(out_wav: Path, seconds: float) -> None:
    """Loop/trim + fade the rendered track to the exact requested length."""
    import soundfile as sf

    audio, sr = sf.read(str(out_wav), dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    need = int(seconds * sr)
    if len(audio) < need:
        reps = int(np.ceil(need / max(1, len(audio))))
        audio = np.tile(audio, reps)[:need]
    else:
        audio = audio[:need]
    fade = min(int(1.5 * sr), need // 2)
    if fade > 0:
        audio[:fade] *= np.linspace(0, 1, fade)
        audio[-fade:] *= np.linspace(1, 0, fade)
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak > 1.0:
        audio /= peak
    sf.write(str(out_wav), audio, sr, subtype="PCM_16")


def generate_bgm(
    emotion: str | None = None,
    emotions: list[str] | None = None,
    params: dict[str, Any] | None = None,
    seed: int = 0,
    seconds: float = 30.0,
    out_wav: Path | str = "",
    volume: float = 0.9,
    model_dir: Path | str = "",
    quiet: bool = True,
) -> dict[str, Any]:
    """Compose one deterministic track. Returns the result contract."""
    global _model

    from pathlib import Path as _P

    import onnxruntime as rt

    from .remote import ensure_model

    model_dir = _P(model_dir)
    out_wav = _P(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    brief = _brief(emotion, emotions, params)
    seconds = float(max(6.0, min(180.0, seconds)))
    # events ~ seconds * (bpm/60) bars worth of tokens; generous ceiling then trim
    max_events = int(max(64, min(2048, seconds * 32)))

    ensure_model(model_dir, include_soundfont=True, quiet=quiet)

    if _model is None:
        rt.set_default_logger_severity(3)
        opts = rt.SessionOptions()
        base = rt.InferenceSession(str(model_dir / "model_base.onnx"), sess_options=opts, providers=["CPUExecutionProvider"])
        token = rt.InferenceSession(str(model_dir / "model_token.onnx"), sess_options=opts, providers=["CPUExecutionProvider"])
        from .tokenizer import MIDITokenizer

        cfg = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
        tk = cfg.get("tokenizer", {})
        tok = MIDITokenizer(str(tk.get("version") or "v2"))
        tok.set_optimise_midi(bool(tk.get("optimise_midi", True)))
        from .model import MidiModelPair

        _model = MidiModelPair(base, token, tok)

    pair, tokenizer = _model, _model.tokenizer
    prompt, disable_patch_change, disable_channels = _build_prompt(tokenizer, brief)
    generator = np.random.RandomState(int(seed) & 0x7FFFFFFF)

    mid_seq: list[list[int]] = []
    n_events = 0
    for seq in pair.generate(
        prompt=prompt,
        batch_size=1,
        max_len=max_events,
        temp=brief["temp"],
        top_p=brief["top_p"],
        top_k=brief["top_k"],
        disable_patch_change=disable_patch_change,
        disable_control_change=False,
        disable_channels=disable_channels,
        generator=generator,
    ):
        mid_seq.append([int(x) for x in seq[0]])
        n_events += 1

    if not mid_seq:
        raise RuntimeError("the model produced no events")
    midi_score = tokenizer.detokenize(mid_seq)
    renderer = _render_wav(midi_score, seconds, out_wav, model_dir, quiet)
    if not out_wav.exists() or out_wav.stat().st_size < 1000:
        raise RuntimeError("bgm rendering produced no audio")
    import soundfile as sf

    audio, sr = sf.read(str(out_wav), dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if volume != 1.0:
        audio = audio * float(volume)
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak > 1.0:
            audio /= peak
        sf.write(str(out_wav), audio, sr, subtype="PCM_16")
    composed_s = len(audio) / sr
    # inspection copy next to the wav (the engine documents this)
    try:
        import copy as _copy

        from .midi import score2midi as _s2m

        out_wav.with_suffix(".composition.mid").write_bytes(_s2m(midi_score))
    except Exception:  # noqa: BLE001
        pass
    return {
        "renderer": renderer,
        "tempo": brief["tempo"],
        "key": str(brief.get("key")),
        "instruments": list(brief["instruments"]),
        "drum_kit": str(brief.get("drum_kit")),
        "mood": str(emotion or ""),
        "seed": int(seed),
        "temp": brief["temp"],
        "top_p": brief["top_p"],
        "top_k": brief["top_k"],
        "composed_events": n_events,
        "composed_duration_s": round(composed_s, 2),
        "seconds": round(seconds, 2),
        "wav": str(out_wav),
    }
