"""Word-level captions from faster-whisper (local, no API key).

The generated narration is transcribed, word timestamps are extracted and
grouped into caption cues. Cues are burned into the frames through a fully
custom HTML/CSS template (see spec.Captions) and also exported as VTT/SRT.
"""
from __future__ import annotations

import bisect
import difflib
import html
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from .config import LOG, write_json_atomic
from .spec import Captions, Project, Scene
from .timeline import SceneTiming

_WHISPER = None
_WHISPER_NAME = ""

_SENTENCE_END = re.compile(r"[.!?]+[\"')\]]*$")
_ABBREV = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "no",
    "e.g", "i.e", "etc", "vs", "inc", "ltd", "co", "approx", "vs.",
}


def _word_closes_sentence(word_text: str) -> bool:
    """True when a narration word ends its sentence (. ! ? with optional
    closing quotes/brackets/ellipses). The NEXT word then starts a new one.
    Common abbreviation periods (e.g., etc., Mr.) do not close a sentence."""
    stripped = word_text.strip().lower()
    if _SENTENCE_END.search(stripped):
        stem = stripped.rstrip(".!?\"')]").rstrip(".!?")
        if stem in _ABBREV:
            return False
        return True
    return False


def _get_whisper(model_name: str):
    global _WHISPER, _WHISPER_NAME
    if _WHISPER is None or _WHISPER_NAME != model_name:
        from faster_whisper import WhisperModel  # local import: heavy

        LOG.info("loading faster-whisper model %s (first run downloads it)", model_name)
        _WHISPER = WhisperModel(
            model_name,
            device="cpu",
            compute_type="int8",
            cpu_threads=max(1, min(4, os.cpu_count() or 2)),
        )
        _WHISPER_NAME = model_name
    return _WHISPER


def _resample_16k(path: Path) -> np.ndarray:
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(path),
        "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 16k resample failed: {proc.stderr[-400:].decode(errors='ignore')}")
    return np.frombuffer(proc.stdout, dtype=np.float32)


def transcribe_words(
    wav_path: Path,
    model_name: str = "base.en",
    language: str | None = None,
) -> list[dict[str, Any]]:
    """Transcribe a narration WAV into word dicts with start/end/text."""
    audio = _resample_16k(wav_path)
    if audio.size == 0:
        return []
    model = _get_whisper(model_name)
    lang = language
    if lang is None and model_name.endswith(".en"):
        lang = "en"
    segments, info = model.transcribe(
        audio,
        language=lang,
        beam_size=1,
        word_timestamps=True,
        vad_filter=False,
    )
    words: list[dict[str, Any]] = []
    for seg in segments:
        for w in seg.words or []:
            words.append(
                {
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "word": w.word,
                }
            )
    LOG.info("whisper: %d words, lang=%s, dur=%.2fs", len(words), info.language, info.duration)
    return words


def _norm_token(word: str) -> str:
    return re.sub(r"[^0-9a-z']", "", word.lower())


def align_script_words(
    script: str,
    heard: list[dict[str, Any]],
    min_match: float = 0.5,
) -> list[dict[str, Any]]:
    """Take the words from the script and the timings from the transcription.

    Whisper mishears ("JSON" as "Jason") and, over the silence most scenes end
    with, invents words and repeats whole sentences. The script is known, so it
    supplies the text; the transcription only says when each word is spoken.
    Words the transcription missed get an interpolated slot between their
    neighbours. Returns [] when too few words line up, so the caller can fall
    back to linear timing rather than trust a bad alignment.
    """
    tokens = re.findall(r"\S+", script or "")
    if not tokens or not heard:
        return []

    matcher = difflib.SequenceMatcher(
        a=[_norm_token(w["word"]) for w in heard],
        b=[_norm_token(t) for t in tokens],
        autojunk=False,
    )
    blocks = [b for b in matcher.get_matching_blocks() if b.size]
    matched = sum(b.size for b in blocks)
    if matched < max(1, int(len(tokens) * min_match)):
        return []

    spans: list[tuple[float, float] | None] = [None] * len(tokens)
    for block in blocks:
        for k in range(block.size):
            source = heard[block.a + k]
            spans[block.b + k] = (float(source["start"]), float(source["end"]))

    durations = sorted(max(0.08, span[1] - span[0]) for span in spans if span and span[1] > span[0])
    typical = durations[len(durations) // 2] if durations else 0.25
    # Words heard before the first match usually belong to the first script token
    # ("Render Kit" heard for "RenderKit."), so they set where the gap starts.
    lead = heard[: blocks[0].a]

    index = 0
    while index < len(tokens):
        if spans[index] is not None:
            index += 1
            continue
        end_of_gap = index
        while end_of_gap < len(tokens) and spans[end_of_gap] is None:
            end_of_gap += 1
        previous = spans[index - 1] if index else None
        following = spans[end_of_gap] if end_of_gap < len(tokens) else None
        if previous and following:
            step = max(0.0, following[0] - previous[1]) / (end_of_gap - index)
            for k in range(index, end_of_gap):
                start = previous[1] + step * (k - index)
                spans[k] = (start, start + step)
        elif following:
            start = float(lead[0]["start"]) if lead else max(0.0, following[0] - typical * (end_of_gap - index))
            step = max(0.0, following[0] - start) / (end_of_gap - index)
            for k in range(index, end_of_gap):
                spans[k] = (start + step * (k - index), start + step * (k - index + 1))
        else:
            start = previous[1] if previous else 0.0
            for k in range(index, end_of_gap):
                spans[k] = (start + typical * (k - index), start + typical * (k - index + 1))
        index = end_of_gap

    words: list[dict[str, Any]] = []
    cursor = 0.0
    for token, span in zip(tokens, spans):
        start, end = span or (cursor, cursor + typical)
        start = max(start, cursor)
        end = max(end, start + 0.05)
        words.append({"start": round(start, 3), "end": round(end, 3), "word": f" {token}"})
        cursor = start
    return words


def build_cues(
    words: list[dict[str, Any]],
    max_words: int = 6,
    max_chars: int = 42,
    min_duration: float = 0.7,
    gap: float = 0.04,
) -> list[dict[str, Any]]:
    """Group narration words into caption cues.

    v7: cues never cross a sentence boundary. Words are first split into
    sentences (a word ending with . ! or ? closes its sentence), then each
    sentence is grouped into cues under the max_words/max_chars/pause rules.
    Every cue carries ``sentence`` (its 0-based sentence index) so the beat
    layer can expose per-sentence visual events (rk.sentence) and the
    picture can change exactly when the script changes topic.
    """
    if not words:
        return []

    # ---- split into sentences: a cue must never span two of them --------
    sentence_groups: list[list[dict[str, Any]]] = []
    cur_sentence: list[dict[str, Any]] = []
    for w in words:
        cur_sentence.append(w)
        if _word_closes_sentence(str(w.get("word", ""))):
            sentence_groups.append(cur_sentence)
            cur_sentence = []
    if cur_sentence:
        sentence_groups.append(cur_sentence)

    cues: list[dict[str, Any]] = []
    for s_index, s_words in enumerate(sentence_groups):
        groups: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        chars = 0
        for w in s_words:
            text = w["word"]
            clean_len = len(text.strip())
            pause = (w["start"] - cur[-1]["end"]) if cur else 0.0
            if cur and (
                len(cur) >= max_words
                or chars + clean_len + 1 > max_chars
                or pause > 0.7
            ):
                groups.append(cur)
                cur, chars = [], 0
            cur.append(w)
            chars += clean_len + 1
        if cur:
            groups.append(cur)

        for g in groups:
            start = float(g[0]["start"])
            end = float(g[-1]["end"])
            text = re.sub(r"\s+", " ", "".join(x["word"] for x in g)).strip()
            if not text:
                continue
            cues.append(
                {
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "text": text,
                    "sentence": s_index,
                    "words": [
                        {"start": round(float(x["start"]), 3), "end": round(float(x["end"]), 3), "word": x["word"]}
                        for x in g
                    ],
                }
            )

    # enforce minimum duration and a small gap, without overlapping the next cue
    for i, cue in enumerate(cues):
        cue["end"] = max(cue["end"], cue["start"] + min_duration)
        if i + 1 < len(cues):
            limit = cues[i + 1]["start"] - gap
            if cue["end"] > limit:
                cue["end"] = max(cue["start"] + 0.2, limit)
    out = [c for c in cues if c["end"] > c["start"]]
    total = len(sentence_groups)
    for c in out:
        c["sentences"] = total
    return out


def linear_fallback_cues(
    text: str,
    start: float,
    duration: float,
    cfg: Captions,
) -> list[dict[str, Any]]:
    """Deterministic caption timing when there is no audio (silent scene)."""
    words = re.findall(r"\S+", text)
    if not words or duration <= 0:
        return []
    total = len(words)
    step = duration / total
    word_dicts = [
        {"start": round(start + i * step, 3), "end": round(start + (i + 1) * step, 3), "word": f" {w}"}
        for i, w in enumerate(words)
    ]
    cues = build_cues(word_dicts, cfg.max_words, cfg.max_chars, cfg.min_duration, cfg.gap)
    limit = start + duration
    for c in cues:
        c["end"] = min(c["end"], limit)
        if c["end"] <= c["start"]:
            c["end"] = min(limit, c["start"] + 0.2)
    return [c for c in cues if c["end"] > c["start"]]


def build_scene_cues(
    scene: Scene,
    timing: SceneTiming,
    fps: int,
    wav_path: Path | None,
    cfg: Captions,
    whisper_model: str,
) -> tuple[list[dict[str, Any]], str]:
    """Cues for one scene in global video time. Returns (cues, mode)."""
    if not cfg.enabled or not scene.narration:
        return [], "disabled"
    # v9.5: cues anchor to the AUDIO position (sequential), not the visual
    # start - a live boundary moves the visuals earlier than the voice, and
    # captions must stay glued to what is SPOKEN. scene_cues slices these
    # global cues by the visual window, so the on-screen local time lands
    # exactly on the spoken word even across boundaries.
    scene_start = timing.audio_start / fps  # audio track position (v9.5)
    audio_offset = scene_start + timing.voice_offset
    if wav_path and wav_path.exists():
        try:
            heard = transcribe_words(wav_path, cfg.model or whisper_model, cfg.language)
            words = align_script_words(scene.narration, heard)
            if words:
                cues = build_cues(words, cfg.max_words, cfg.max_chars, cfg.min_duration, cfg.gap)
                for c in cues:
                    c["start"] = round(c["start"] + audio_offset, 3)
                    c["end"] = round(c["end"] + audio_offset, 3)
                    for w in c["words"]:
                        w["start"] = round(w["start"] + audio_offset, 3)
                        w["end"] = round(w["end"] + audio_offset, 3)
                return cues, "whisper"
            LOG.warning("whisper returned no words for scene %s; using linear timing", scene.id)
        except Exception as e:  # noqa: BLE001
            LOG.warning("whisper failed for scene %s (%s); using linear timing", scene.id, e)
    duration = timing.voice_duration or max(0.1, timing.duration - timing.voice_offset - 0.3)
    cues = linear_fallback_cues(scene.narration, audio_offset + 0.04, duration, cfg)
    return cues, "linear"


def build_project_cues(
    project: Project,
    timings: list[SceneTiming],
    voice_files: dict[str, Path],
    bundle: Path,
) -> dict[str, Any]:
    """Build all cues, write captions.json + WebVTT + SRT into the bundle."""
    cfg = project.captions
    all_cues: list[dict[str, Any]] = []
    per_scene: dict[str, Any] = {}
    for scene, timing in zip(project.scenes, timings):
        wav = voice_files.get(scene.id)
        cues, mode = build_scene_cues(scene, timing, project.fps, wav, cfg, project.render.whisper_model)
        per_scene[scene.id] = {"mode": mode, "cues": len(cues)}
        all_cues.extend(cues)
    all_cues.sort(key=lambda c: c["start"])
    write_json_atomic(bundle / "captions" / "cues.json", {"cues": all_cues, "scenes": per_scene})
    vtt = bundle / "captions" / "captions.vtt"
    srt = bundle / "captions" / "captions.srt"
    if all_cues:
        write_vtt(all_cues, vtt)
        write_srt(all_cues, srt)
    else:
        for stale in (vtt, srt):
            stale.unlink(missing_ok=True)
    return {"cues": all_cues, "scenes": per_scene}


def _ts(seconds: float, sep: str = ".") -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def write_vtt(cues: list[dict[str, Any]], path: Path) -> bool:
    """Write a WebVTT track. Returns False (writing nothing) when there are no cues."""
    if not cues:
        return False
    lines = ["WEBVTT", ""]
    for i, c in enumerate(cues, 1):
        lines.append(str(i))
        lines.append(f"{_ts(c['start'])} --> {_ts(c['end'])}")
        lines.append(html.escape(c["text"]))
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return True


def write_srt(cues: list[dict[str, Any]], path: Path) -> bool:
    """Write a SubRip track. Returns False (writing nothing) when there are no cues.

    An empty file is not a valid caption track and GitHub rejects zero-byte
    release assets, so nothing is written at all when captions are disabled.
    """
    if not cues:
        return False
    lines = []
    for i, c in enumerate(cues, 1):
        lines.append(str(i))
        lines.append(f"{_ts(c['start'], ',')} --> {_ts(c['end'], ',')}")
        lines.append(c["text"])
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return True


def cue_index_at(cues: list[dict[str, Any]], t: float) -> int:
    """Index of the cue visible at time t, or -1."""
    starts = [c["start"] for c in cues]
    i = bisect.bisect_right(starts, t) - 1
    if 0 <= i < len(cues) and cues[i]["start"] <= t < cues[i]["end"]:
        return i
    return -1


def active_word_index(cue: dict[str, Any] | None, t: float) -> int:
    if not cue:
        return -1
    for i, w in enumerate(cue.get("words", [])):
        if w["start"] <= t < w["end"]:
            return i
    return -1


def render_caption_html(cue: dict[str, Any], template: str) -> str:
    text = html.escape(cue["text"])
    out = template.replace("{{text}}", text)
    if "{{words}}" in template:
        spans = []
        for w in cue.get("words", []):
            spans.append(
                f'<span class="rk-w" data-s="{w["start"]}" data-e="{w["end"]}">{html.escape(w["word"])}</span>'
            )
        out = out.replace("{{words}}", "".join(spans))
    return out


def load_cues(bundle: Path) -> list[dict[str, Any]]:
    p = bundle / "captions" / "cues.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8")).get("cues", [])
