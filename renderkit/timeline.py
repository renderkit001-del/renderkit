"""Timeline math: scene durations, exact frame counts, chunk plan, audio track."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

from .config import LOG, write_json_atomic
from .spec import Project, Scene

AUDIO_SR = 24000  # Kokoro native rate


@dataclass
class SceneTiming:
    id: str
    index: int
    start_frame: int
    frames: int
    duration: float
    voice_offset: float = 0.0
    voice_duration: float = 0.0
    narration: str = ""
    audio_file: str = ""

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass
class Chunk:
    index: int
    scene_indices: list[int]
    scene_ids: list[str]
    start_frame: int
    end_frame: int
    frames: int
    duration: float



def compute_timeline(
    project: Project,
    voice_durations: dict[str, float] | None = None,
    voice_files: dict[str, str] | None = None,
) -> list[SceneTiming]:
    """Resolve scene durations and exact 60fps frame counts."""
    voice_durations = voice_durations or {}
    voice_files = voice_files or {}
    fps = project.fps
    timings: list[SceneTiming] = []
    cursor = 0
    for i, scene in enumerate(project.scenes):
        vd = float(voice_durations.get(scene.id, 0.0))
        min_needed = scene.lead_in + vd + scene.tail if vd > 0 else 0.0
        if scene.duration is not None:
            duration = float(scene.duration)
            if min_needed > duration + 0.02:
                LOG.warning(
                    "scene %s: duration %.2fs is shorter than audio (%.2fs); using %.2fs",
                    scene.id, duration, min_needed, min_needed,
                )
                duration = min_needed
        else:
            duration = scene.lead_in + vd + scene.tail
        frames = max(1, int(round(duration * fps)))
        snapped = frames / fps
        if abs(snapped - duration) > 0.02:
            LOG.debug("scene %s duration snapped to %.3fs (%d frames)", scene.id, snapped, frames)
        timings.append(
            SceneTiming(
                id=scene.id,
                index=i,
                start_frame=cursor,
                frames=frames,
                duration=snapped,
                voice_offset=scene.lead_in,
                voice_duration=vd,
                narration=scene.narration,
                audio_file=voice_files.get(scene.id, ""),
            )
        )
        cursor += frames
    return timings


def total_frames(timings: list[SceneTiming]) -> int:
    return sum(t.frames for t in timings)


def plan_chunks(timings: list[SceneTiming], fps: int, max_seconds: float, max_chunks: int) -> list[Chunk]:
    """Group whole scenes into render chunks (never split a scene)."""
    if not timings:
        return []
    max_frames = max(1, int(round(max_seconds * fps)))
    groups: list[list[SceneTiming]] = []
    cur: list[SceneTiming] = []
    cur_frames = 0
    for t in timings:
        if cur and cur_frames + t.frames > max_frames:
            groups.append(cur)
            cur, cur_frames = [], 0
        cur.append(t)
        cur_frames += t.frames
    if cur:
        groups.append(cur)

    # Keep at most max_chunks chunks by merging the smallest neighbours.
    while len(groups) > max_chunks:
        best_i, best_sum = 0, float("inf")
        for i in range(len(groups) - 1):
            s = sum(x.frames for x in groups[i]) + sum(x.frames for x in groups[i + 1])
            if s < best_sum:
                best_i, best_sum = i, s
        groups[best_i : best_i + 2] = [groups[best_i] + groups[best_i + 1]]

    chunks: list[Chunk] = []
    idx = 0
    for g in groups:
        ids = [t.id for t in g]
        scene_indices = [t.index for t in g]
        frames = sum(t.frames for t in g)
        chunks.append(
            Chunk(
                index=len(chunks),
                scene_indices=scene_indices,
                scene_ids=ids,
                start_frame=g[0].start_frame,
                end_frame=g[-1].end_frame,
                frames=frames,
                duration=frames / fps,
            )
        )
        idx += 1
    # sanity: coverage is exact and contiguous
    assert chunks[0].start_frame == timings[0].start_frame
    assert chunks[-1].end_frame == timings[-1].end_frame
    assert sum(c.frames for c in chunks) == sum(t.frames for t in timings)
    return chunks


def build_audio_track(
    project: Project,
    timings: list[SceneTiming],
    out_path: Path,
    sample_rate: int = AUDIO_SR,
) -> Path:
    """Place each scene's narration on a single silent timeline."""
    total = max(1, total_frames(timings)) / project.fps
    samples = int(math.ceil(total * sample_rate)) + sample_rate // 2
    track = np.zeros(samples, dtype=np.float32)
    fps = project.fps
    for t in timings:
        if not t.audio_file:
            continue
        path = Path(t.audio_file)
        if not path.exists():
            LOG.warning("missing narration audio for %s: %s", t.id, path)
            continue
        audio, sr = sf.read(str(path), dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sr != sample_rate:
            raise ValueError(f"audio {path} must be {sample_rate}Hz, got {sr}")
        start = int(round((t.start_frame / fps + t.voice_offset) * sample_rate))
        end = min(len(track), start + len(audio))
        if end > start:
            track[start:end] += audio[: end - start]
    peak = float(np.max(np.abs(track))) if len(track) else 0.0
    if peak > 1.0:
        LOG.warning("audio peak %.2f > 1.0, normalizing", peak)
        track /= peak
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), track, sample_rate, subtype="PCM_16")
    return out_path


def write_timing_files(
    bundle: Path,
    timings: list[SceneTiming],
    chunks: list[Chunk],
    fps: int,
) -> None:
    write_json_atomic(
        bundle / "timeline.json",
        {
            "fps": fps,
            "total_frames": total_frames(timings),
            "duration": total_frames(timings) / fps,
            "scenes": [
                {**asdict(t), "start_seconds": t.start_frame / fps, "end_seconds": t.end_frame / fps}
                for t in timings
            ],
        },
    )
    write_json_atomic(
        bundle / "chunks.json",
        {
            "count": len(chunks),
            "chunks": [
                {
                    **asdict(c),
                    "start_seconds": c.start_frame / fps,
                    "duration": c.duration,
                }
                for c in chunks
            ],
        },
    )


def load_timeline(bundle: Path) -> tuple[dict, list[dict]]:
    data = json.loads((bundle / "timeline.json").read_text(encoding="utf-8"))
    return data, data["scenes"]


def load_chunks(bundle: Path) -> dict:
    return json.loads((bundle / "chunks.json").read_text(encoding="utf-8"))


def scene_frame_count(scene: Scene, timing: SceneTiming) -> int:
    return timing.frames
