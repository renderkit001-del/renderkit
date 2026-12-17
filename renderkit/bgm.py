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

Fail-soft by design: when the model cannot run (offline runner, missing
package, disk limits) the render continues without music and the report
says why. BGM is a creative layer, never a blocker.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from .config import cache_dir, ensure_dir
from .spec import Project

LOG = logging.getLogger("renderkit.bgm")

MODEL_VERSION = "skytnt-midi-model-tv2o-medium-onnx-v1"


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
