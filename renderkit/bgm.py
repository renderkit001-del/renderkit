"""AI background music: the midi-model composition wired into renders.

Uses the keyless model host repo (github.com/coreselfmastery/bgm - the
fetch-model Action publishes SkyTNT/midi-model tv2o-medium ONNX there).
The emotion layer (28-emotion go_emotions) conditions the composition; the
midi-model composes deterministically from the seed; fluidsynth (or the
bgm repo's built-in pure synth) renders the WAV; the engine mixes it under
the narration through the normal music path.

``music: {"source": "ai"}`` in a project spec turns this on. The agent can
pin ``music.mood`` (one of 28 emotions), ``music.seed`` or full manual
``music.params`` (tempo/key/instruments/drum_kit/temp/top_p/max_events).

v9 adds ``bgm_tracks``: several tracks, each scoring its own act of the
story (calm opening, tense middle, triumphant end), each conditioned on
that act's dominant sentence emotion (or its own pinned mood), mixed with
equal-power crossfades into one timeline by the engine.

Fail-soft by design: when the model cannot run (offline runner, missing
package, disk limits) the render continues without music and the report
says why. BGM is a creative layer, never a blocker.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .config import cache_dir, ensure_dir
from .spec import BgmTrack, Project

LOG = logging.getLogger("renderkit.bgm")

MODEL_VERSION = "skytnt-midi-model-tv2o-medium-onnx-v1"
MIX_RATE = 48000
# go_emotions argmax is neutral-heavy on narration; a non-neutral label only
# takes the act when the sentences back it up (count share or score mass).
_ACT_NON_NEUTRAL_SHARE = 0.25
_ACT_NON_NEUTRAL_MASS = 0.10


def _model_dir() -> Path:
    return ensure_dir(cache_dir() / "bgm-model")


def compose_bgm(
    project: Project,
    emotions: dict[str, Any],
    duration_s: float,
    out_wav: Path,
) -> dict[str, Any] | None:
    """Compose + render one deterministic AI BGM track. Fail-soft.

    Returns the result dict (renderer, tempo, key, ...) or None on failure.
    """
    music = project.music
    if music is None:
        return None
    try:
        from bgm.pipeline import generate_bgm
        from bgm.remote import ensure_model as ensure_bgm_model
    except Exception as e:  # noqa: BLE001
        LOG.warning("AI BGM unavailable (bgm package not installed: %s)", e)
        return None

    params: dict[str, Any] = dict(music.params or {})
    seed = music.seed
    if seed is None:
        from .emotion import project_seed

        seed = project_seed(project.id)
    seconds = max(6.0, float(duration_s))
    arc: list[str] = []
    if emotions.get("available"):
        arc = list(emotions.get("arc") or [])

    # mood selection: explicit label > params-only > the script's arc
    mood = str(music.mood or "").strip()
    kwargs: dict[str, Any] = {
        "seed": int(seed),
        "seconds": seconds,
        "out_wav": out_wav,
        "volume": max(0.05, min(1.0, float(music.volume or 0.9))),
        "model_dir": _model_dir(),
        "quiet": True,
    }
    try:
        ensure_bgm_model(_model_dir(), include_soundfont=True, quiet=True)
    except Exception as e:  # noqa: BLE001
        LOG.warning("AI BGM model fetch failed: %s", e)
        return None
    try:
        if mood:
            result = generate_bgm(emotion=mood, params=params or None, **kwargs)
        elif params:
            result = generate_bgm(params=params, **kwargs)
        elif arc:
            result = generate_bgm(emotions=arc, **kwargs)
        else:
            result = generate_bgm(emotion="neutral", **kwargs)
    except Exception as e:  # noqa: BLE001
        LOG.warning("AI BGM composition failed: %s", e)
        return None

    # Free the model right now: composition happens in prepare, chunk
    # rendering never needs it, and a resident 940MB session would sit
    # under Chromium for the whole render (peak-memory - and swap-death on
    # small CI runners).
    try:
        from bgm import pipeline as _pipeline

        _pipeline._model = None
        import gc

        gc.collect()
    except Exception:  # noqa: BLE001 - releasing is best-effort
        pass

    info = {
        "model": MODEL_VERSION,
        "renderer": result.get("renderer", "?"),
        "seed": int(seed),
        "tempo": result.get("tempo"),
        "key": result.get("key"),
        "instruments": result.get("instruments") or [],
        "drum_kit": result.get("drum_kit"),
        "mood_source": "music.mood" if mood else ("music.params" if params else ("emotion arc" if arc else "neutral")),
        "composed_events": result.get("composed_events"),
        "composed_duration_s": result.get("composed_duration_s"),
        "seconds": result.get("seconds"),
        "wav": str(out_wav),
    }
    LOG.info(
        "AI BGM composed: seed=%s tempo=%s key=%s renderer=%s (%s events, %.1fs composed)",
        info["seed"], info["tempo"], info["key"], info["renderer"],
        info["composed_events"] or 0, info["composed_duration_s"] or 0.0,
    )
    return info


# ---------------------------------------------------------------------------
# v9: multi-BGM storytelling
# ---------------------------------------------------------------------------


def dominant_act_label(moods: list[dict[str, Any]]) -> str:
    """The feeling that should score one act of the story.

    go_emotions is neutral-heavy on narration (an expository script really
    does read as neutral), so neutral keeps the act ONLY when the sentences
    back it up. Otherwise the strongest non-neutral label wins, judged two
    ways at once: how many sentences carry it (count share) and how
    strongly the model felt it across the act (score mass). Deterministic:
    ties break on the label name.
    """
    if not moods:
        return "neutral"
    counts: dict[str, int] = {}
    masses: dict[str, float] = {}
    for m in moods:
        label = str(m.get("label", "neutral"))
        counts[label] = counts.get(label, 0) + 1
        for k, v in (m.get("scores") or {}).items():
            if k != "neutral" and float(v) > 0.0:
                masses[k] = masses.get(k, 0.0) + float(v)
    non_neutral_counts = {k: v for k, v in counts.items() if k != "neutral"}
    if not non_neutral_counts and not masses:
        return "neutral"
    n = len(moods)
    by_count = max(non_neutral_counts, key=lambda k: (non_neutral_counts[k], k)) if non_neutral_counts else None
    if by_count and non_neutral_counts[by_count] / n >= _ACT_NON_NEUTRAL_SHARE:
        return by_count
    if masses:
        by_mass = max(masses, key=lambda k: (round(masses[k], 9), k))
        if masses[by_mass] / n >= _ACT_NON_NEUTRAL_MASS:
            return by_mass
    return "neutral"


def resolve_track_windows(
    tracks: list[BgmTrack],
    scene_spans: dict[str, tuple[float, float]],
    total_s: float,
) -> list[tuple[BgmTrack, float, float]]:
    """Turn per-track scenes/start/end hints into concrete windows.

    Resolution order for ``start``: explicit seconds > the first listed
    scene's start > the previous track's resolved end (so acts chain). For
    ``end``: explicit seconds > the last listed scene's end > the next
    track's start > the video end. Windows are clamped to the timeline and
    overlapping neighbours are legal (the crossfade mixer owns the blend).
    """
    resolved: list[tuple[BgmTrack, float, float]] = []
    cursor = 0.0
    for i, t in enumerate(tracks):
        start = t.start
        if start is None and t.scenes:
            starts = [scene_spans[s][0] for s in t.scenes if s in scene_spans]
            start = min(starts) if starts else None
        if start is None:
            start = cursor
        end = t.end
        if end is None and t.scenes:
            ends = [scene_spans[s][1] for s in t.scenes if s in scene_spans]
            end = max(ends) if ends else None
        if end is None:
            nxt = tracks[i + 1] if i + 1 < len(tracks) else None
            end = nxt.start if (nxt is not None and nxt.start is not None) else total_s
        start = max(0.0, min(float(start), total_s))
        end = max(start, min(float(end), total_s))
        if end - start < 0.05:
            end = min(total_s, start + 0.05)
        resolved.append((t, start, end))
        cursor = end
    return resolved


def mix_bgm_tracks(
    items: list[dict[str, Any]],
    total_s: float,
    sample_rate: int = MIX_RATE,
) -> Any:
    """Mix decoded track buffers into one stereo float32 timeline.

    Each item: {audio (float32 [n, 2]), start, volume, fade_in, fade_out}.
    Fades are applied over the audio's own edges with equal-power curves
    (sin^2 in, cos^2 out), so a track authored as ``window + crossfade``
    seconds with a ``crossfade`` fade_out hands over to its neighbour at
    matched volumes without a dip (sin^2 + cos^2 = 1). Pure numpy, fully
    deterministic, unit-tested.
    """
    import numpy as np

    n = int(round(total_s * sample_rate))
    mix = np.zeros((n, 2), dtype=np.float32)
    for it in items:
        audio = np.asarray(it["audio"], dtype=np.float32)
        if audio.ndim == 1:
            audio = np.stack([audio, audio], axis=1)
        if audio.shape[1] == 1:
            audio = np.repeat(audio, 2, axis=1)
        length = audio.shape[0]
        fi = max(0, min(int(round(float(it.get("fade_in", 0.0)) * sample_rate)), length))
        fo = max(0, min(int(round(float(it.get("fade_out", 0.0)) * sample_rate)), length))
        env = np.ones(length, dtype=np.float32)
        if fi > 0:
            env[:fi] = np.sin(np.linspace(0.0, np.pi / 2.0, fi)) ** 2
        if fo > 0:
            env[-fo:] = np.cos(np.linspace(0.0, np.pi / 2.0, fo)) ** 2
        if fi == 0 and fo == 0:
            # taper tiny edges so a hard cut never clicks
            edge = min(length, int(0.01 * sample_rate))
            if edge:
                taper = np.linspace(0.0, 1.0, edge)
                env[:edge] = np.minimum(env[:edge], taper)
                env[-edge:] = np.minimum(env[-edge:], taper[::-1])
        audio = audio * env[:, None] * float(it.get("volume", 1.0))
        start_i = int(round(float(it["start"]) * sample_rate))
        start_i = max(0, min(start_i, n))
        end_i = min(n, start_i + length)
        if end_i > start_i:
            mix[start_i:end_i] += audio[: end_i - start_i]
    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    if peak > 0.95:
        mix *= 0.95 / peak
    return mix


def _loop_audio(audio: Any, needed: int, sample_rate: int) -> Any:
    """Tile a decoded track (with 10ms edge tapers) to ``needed`` samples."""
    import numpy as np

    if audio.shape[0] >= needed:
        return audio[:needed]
    edge = min(needed, int(0.01 * sample_rate))
    out = np.zeros((needed, audio.shape[1]), dtype=np.float32)
    block = audio.copy()
    if edge and block.shape[0] > 2 * edge:
        taper = np.linspace(0.0, 1.0, edge)
        block[:edge] *= taper[:, None]
        block[-edge:] *= taper[::-1][:, None]
    pos = 0
    while pos < needed:
        chunk = block[: min(block.shape[0], needed - pos)]
        out[pos : pos + chunk.shape[0]] = chunk
        pos += chunk.shape[0]
    return out


def compose_bgm_tracks(
    project: Project,
    emotions: dict[str, Any],
    scene_spans: dict[str, tuple[float, float]],
    total_s: float,
    audio_dir: Path,
) -> dict[str, Any] | None:
    """Compose + mix every ``bgm_tracks`` entry. Fail-soft per track.

    Returns {"tracks": [...info per track...], "wav": path} with the final
    crossfaded mix written to ``<audio_dir>/music.wav`` (the exact file the
    join step already muxes), or None when every track failed.
    """
    if not project.bgm_tracks:
        return None
    try:
        from bgm.pipeline import generate_bgm
        from bgm.remote import ensure_model as ensure_bgm_model
    except Exception as e:  # noqa: BLE001
        LOG.warning("AI BGM unavailable (bgm package not installed: %s)", e)
        return None
    try:
        ensure_bgm_model(_model_dir(), include_soundfont=True, quiet=True)
    except Exception as e:  # noqa: BLE001
        LOG.warning("AI BGM model fetch failed: %s", e)
        return None

    audio_dir = Path(audio_dir)
    tracks_dir = ensure_dir(audio_dir / "bgm")
    windows = resolve_track_windows(project.bgm_tracks, scene_spans, total_s)

    # boundary fades: cf between window i and i+1 (owned by track i)
    boundaries: list[float] = []
    for i, (t, start, end) in enumerate(windows):
        cf = 0.0
        if i + 1 < len(windows):
            nxt_start = windows[i + 1][1]
            if nxt_start <= end + 1e-6 and nxt_start >= start:
                cf = max(0.0, min(float(t.crossfade), float(end - start) / 2.0, 8.0))
        boundaries.append(cf)

    scene_moods: dict[str, list[dict[str, Any]]] = {}
    if emotions.get("available"):
        for sid, rec in (emotions.get("scenes") or {}).items():
            scene_moods[sid] = list(rec.get("moods") or [])

    import soundfile as sf

    items: list[dict[str, Any]] = []
    infos: list[dict[str, Any]] = []
    for idx, (t, start, end) in enumerate(windows):
        # Contiguous neighbour (next start == this end, or overlapping):
        # hand over with an equal-power crossfade over t.crossfade seconds.
        # A gap (next start > this end) means silence between acts instead.
        boundary_cf = boundaries[idx]
        span = max(4.0, end - start + boundary_cf)
        try:
            if t.is_ai:
                mood = str(t.mood or "").strip()
                act_moods: list[dict[str, Any]] = []
                if not mood and t.scenes:
                    act_moods = [m for s in t.scenes for m in scene_moods.get(s, [])]
                label = mood or (dominant_act_label(act_moods) if act_moods else "neutral")
                seed = t.seed
                if seed is None:
                    from .emotion import project_seed

                    seed = project_seed(f"{project.id}:{t.id}")
                wav_path = tracks_dir / f"track-{idx:02d}-{t.id}.wav"
                result = generate_bgm(
                    emotion=label if not t.params else None,
                    params=dict(t.params) if t.params else None,
                    seed=int(seed),
                    seconds=span,
                    out_wav=wav_path,
                    volume=max(0.05, min(1.0, 0.9)),
                    model_dir=_model_dir(),
                    quiet=True,
                )
                src = wav_path
                info = {
                    "id": t.id,
                    "model": MODEL_VERSION,
                    "renderer": result.get("renderer", "?"),
                    "seed": int(seed),
                    "tempo": result.get("tempo"),
                    "key": result.get("key"),
                    "instruments": result.get("instruments") or [],
                    "drum_kit": result.get("drum_kit"),
                    "mood": label,
                    "mood_source": (
                        "track.mood" if mood else ("act emotion" if act_moods else "neutral")
                    ),
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "crossfade": round(boundary_cf, 3),
                    "source": "ai",
                }
            else:
                from .config import download_to_temp, is_url

                if is_url(t.source):
                    suffix = Path(t.source.split("?")[0]).suffix or ".mp3"
                    src = download_to_temp(t.source, suffix=suffix)
                else:
                    src = Path(t.source)
                info = {
                    "id": t.id,
                    "mood": "",
                    "mood_source": "track file",
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "crossfade": round(boundary_cf, 3),
                    "source": str(t.source)[:200],
                }
        except Exception as e:  # noqa: BLE001 - one broken track never kills the mix
            LOG.warning("BGM track '%s' failed (%s); skipped", t.id, e)
            infos.append({"id": t.id, "error": str(e), "start": round(start, 3), "end": round(end, 3)})
            continue

        # decode + resample to the mix rate (handles mp3/m4a/ogg too)
        import subprocess

        norm = tracks_dir / f"norm-{idx:02d}-{t.id}.wav"
        dec = subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
             "-ar", str(MIX_RATE), "-ac", "2", "-f", "wav", str(norm)],
            capture_output=True,
        )
        if dec.returncode != 0 or not norm.exists():
            LOG.warning("BGM track '%s' could not be decoded; skipped", t.id)
            infos.append({"id": t.id, "error": "ffmpeg decode failed", "start": round(start, 3), "end": round(end, 3)})
            continue
        audio, _sr = sf.read(str(norm), dtype="float32", always_2d=True)
        # loop short clips up to their window (mirrors the single-track
        # mux path's -stream_loop), trim anything past window + crossfade
        needed = int(round(span * MIX_RATE))
        audio = _loop_audio(audio, needed, MIX_RATE)
        info["decoded_s"] = round(audio.shape[0] / MIX_RATE, 3)
        infos.append(info)

        fade_in = boundaries[idx - 1] if idx > 0 and boundaries[idx - 1] > 0.0 else t.fade_in
        fade_out = boundary_cf if boundary_cf > 0.0 else t.fade_out
        items.append(
            {
                "audio": audio,
                "start": start,
                "volume": max(0.05, min(1.0, float(t.volume))),
                "fade_in": fade_in,
                "fade_out": fade_out,
            }
        )

    if not items:
        return None
    mix = mix_bgm_tracks(items, total_s)
    # v9.5: normalise the music mix to a consistent programme level. The
    # two renderers (fluidsynth, the builtin synth) land at very different
    # raw peaks; a fixed target peak means the mix sounds the same from CI
    # and local renders instead of whispering (0.05) or blasting (1.0).
    import numpy as _np

    peak = float(_np.max(_np.abs(mix))) if mix.size else 0.0
    target = 0.38
    if 0.02 < peak < target:
        mix = (mix * (target / peak)).astype("float32")
        LOG.info("multi-BGM: normalised mix peak %.3f -> %.3f", peak, target)
    elif peak <= 0.02:
        LOG.warning("multi-BGM mix is near-silent (peak %.3f)", peak)
    out_wav = audio_dir / "music.wav"
    sf.write(str(out_wav), mix, MIX_RATE, subtype="PCM_16")
    LOG.info("multi-BGM: %d tracks mixed into %s (%.1fs)", len(items), out_wav, total_s)

    try:
        from bgm import pipeline as _pipeline

        _pipeline._model = None
        import gc

        gc.collect()
    except Exception:  # noqa: BLE001
        pass
    return {"tracks": infos, "mixed": True, "wav": str(out_wav)}
