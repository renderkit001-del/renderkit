"""The 28-emotion layer: score every script sentence during prepare.

Runs SamLowe/roberta-base-go_emotions (ONNX int8) fully locally via the
keyless model host repo (github.com/coreselfmastery/emotion - the repo the
fetch-model Action publishes to). No API key, no HF token, CPU only.

The output lands in ``bundle/emotions.json`` and is injected into every
stage as ``INIT.emotions``:

- per scene, one mood record per SENTENCE (the exact same sentence merge
  the runtime CLOCK_JS performs, replicated here so indices align 1:1 with
  ``rk.sentence.index``)
- each record: {label, hue, energy, valence, scores (all 28)}
- the project-wide dominant-emotion arc for BGM conditioning and reports

Fail-soft by design: when the model cannot be fetched (offline runner,
missing package) the layer reports ``available: false`` and every render
proceeds with the neutral mood. Emotion is a creative driver, never a
blocker.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from .browser import scene_cues
from .config import cache_dir, ensure_dir
from .spec import Project

LOG = logging.getLogger("renderkit.emotion")

MODEL_VERSION = "go_emotions-roberta-base-onnx-int8-v1"


def _model_dir() -> Path:
    d = cache_dir() / "emotion-model"
    return ensure_dir(d)


def ensure_emotion_model() -> tuple[bool, str]:
    """Keyless model download (GitHub release first, HF fallback).

    Returns (available, message). Never raises.
    """
    try:
        from emotion import ensure_model as _ensure

        _ensure(_model_dir(), quiet=True)
        return True, "downloaded/verified"
    except Exception as e:  # noqa: BLE001 - fail-soft by contract
        return False, f"model fetch failed: {e}"


class _Scorer:
    """Lazily-built singleton around the emotion package's EmotionModel."""

    _inst: Any = None
    _error: str = ""

    @classmethod
    def get(cls) -> Any | None:
        if cls._inst is not None or cls._error:
            return cls._inst
        try:
            from emotion import EmotionModel

            cls._inst = EmotionModel(_model_dir(), quiet=True)
        except Exception as e:  # noqa: BLE001
            cls._error = str(e)
            LOG.warning("emotion model unavailable: %s", e)
        return cls._inst

    @classmethod
    def error(cls) -> str:
        return cls._error


def _merge_scene_sentences(cues: list[dict[str, Any]]) -> list[str]:
    """Sentence texts for one scene, merged EXACTLY like CLOCK_JS.

    CLOCK_JS builds SENT from the scene-local cues: consecutive cues with
    the same sentence index form one sentence, texts joined by spaces.
    Replicate that here so emotions[i] matches rk.sentence.index == i.
    """
    sent: list[dict[int, Any]] = []
    for c in cues:
        si = c.get("sentence", 0) or 0
        if not sent or sent[-1]["index"] != si:
            sent.append({"index": si, "text": c.get("text", "")})
        else:
            if c.get("text"):
                sent[-1]["text"] = (sent[-1]["text"] + " " + c["text"]).strip()
    return [s["text"] for s in sent if s["text"].strip()]


def score_texts(texts: list[str]) -> list[dict[str, Any]] | None:
    """Score unique texts once; returns {text -> mood record} or None."""
    model = _Scorer.get()
    if model is None:
        return None
    unique = list(dict.fromkeys(t.strip() for t in texts if t.strip()))
    if not unique:
        return {}
    try:
        rows = model.raw_scores(unique)
    except Exception as e:  # noqa: BLE001
        LOG.warning("emotion scoring failed: %s", e)
        return None
    out: dict[str, dict[str, Any]] = {}
    from emotion.labels import mood as mood_of

    for text, scores in zip(unique, rows):
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        dominant = ranked[0][0]
        m = mood_of(dominant)
        out[text] = {
            "label": dominant,
            "hue": m["hue"],
            "energy": m["energy"],
            "valence": m["valence"],
            "scores": scores,
        }
    return out


def project_emotions(
    project: Project,
    cues: list[dict[str, Any]],
    timings: list[dict[str, Any]],
    caption_html: str,
) -> dict[str, Any]:
    """The full emotion layer for a project (fail-soft).

    ``cues`` are the global whisper cues; per-scene slicing uses the same
    ``scene_cues`` helper the renderer uses, so alignment is exact.
    """
    available, msg = True, ""
    if _Scorer.get() is None:
        available, msg = False, _Scorer.error() or "emotion package not installed"
    if not available:
        LOG.warning("emotion layer disabled (%s)", msg)
        return {"available": False, "error": msg, "scenes": {}}

    scenes: dict[str, dict[str, Any]] = {}
    arc_labels: list[str] = []
    all_texts: list[str] = []
    for idx, scene in enumerate(project.scenes):
        local = scene_cues(cues, timings[idx], project.fps, caption_html)
        sentences = _merge_scene_sentences(local)
        all_texts.extend(sentences)
    scored = score_texts(all_texts)
    if scored is None:
        return {"available": False, "error": _Scorer.error() or "scoring failed", "scenes": {}}

    for idx, scene in enumerate(project.scenes):
        local = scene_cues(cues, timings[idx], project.fps, caption_html)
        sentences = _merge_scene_sentences(local)
        moods = [dict(scored[t.strip()]) for t in sentences]
        scene_arc = [m["label"] for m in moods]
        arc_labels.extend(scene_arc)
        scenes[scene.id] = {"arc": scene_arc, "moods": moods}

    return {
        "available": True,
        "model": MODEL_VERSION,
        "labels": None,  # filled by the caller from the model (keeps size small)
        "arc": arc_labels,
        "scenes": scenes,
    }


def write_emotions(bundle: Path, data: dict[str, Any]) -> Path:
    out = bundle / "emotions.json"
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return out


def emotion_summary(data: dict[str, Any]) -> dict[str, Any]:
    """Compact block for meta.json / the render report."""
    if not data.get("available"):
        return {"available": False, "error": data.get("error", "")}
    arc = data.get("arc") or []
    counts: dict[str, int] = {}
    for lab in arc:
        counts[lab] = counts.get(lab, 0) + 1
    top = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return {
        "available": True,
        "model": data.get("model", ""),
        "sentences_scored": len(arc),
        "dominant_mix": [{"label": k, "count": v} for k, v in top],
        "arc": arc[:24],
    }


def release_models() -> None:
    """Drop the emotion model from memory once prepare is done.

    Same reasoning as the BGM release: chunk rendering never scores text,
    and a resident ONNX session would sit under Chromium for the whole
    render.
    """
    cls = _Scorer
    if cls._inst is not None:
        cls._inst = None
        cls._error = ""
        import gc

        gc.collect()


def project_seed(project_id: str) -> int:
    """Deterministic 31-bit seed derived from the project id (for BGM)."""
    return int(hashlib.sha1(project_id.encode("utf-8")).hexdigest()[:8], 16) & 0x7FFFFFFF
