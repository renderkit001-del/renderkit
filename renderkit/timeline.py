"""Timeline math: scene durations, exact frame counts, chunk plan, audio track.

v9.5 SEAMLESS: scenes that share a live boundary OVERLAP. The boundary is
rendered by a boundary stage that keeps BOTH scenes alive at once (the
outgoing scene's last frames and the incoming scene's first frames are
composited by the agent's transition code) - the dip-plate / hard-cut seam
between scene A and scene B is structurally gone. When no live boundary is
authored the timeline is exactly the v8 sequential model.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from .config import LOG, write_json_atomic
from .spec import Project, Scene

AUDIO_SR = 24000  # Kokoro native rate

# v9.5: the boundary hook name that makes a transition "live" (a true
# two-scene composite). Anything else keeps the v8 per-scene overlay model.
BOUNDARY_HOOK = "__rkBoundaryCustom"
MAX_BOUNDARY_FRAMES = 42  # never let a boundary eat more than 0.7s at 60fps


def boundary_frames_for(scene: Scene, fps: int, prev_frames: int, own_frames: int) -> int:
    """Overlap frames for the boundary ENTERING ``scene`` (0 = not live).

    The boundary is driven by this scene's own ``transition`` (its authored
    entrance): live when the transition js declares the boundary hook, and
    its ``duration`` becomes the overlap length, clamped to a third of both
    neighbour scenes and the engine ceiling.
    """
    tr = getattr(scene, "transition", None)
    if tr is None or not (tr.js or ""):
        return 0
    if BOUNDARY_HOOK not in tr.js:
        return 0
    try:
        dur = float(tr.duration or 0.5)
    except (TypeError, ValueError):
        dur = 0.5
    d = int(round(max(0.1, min(1.2, dur)) * fps))
    ceiling = min(MAX_BOUNDARY_FRAMES, max(1, prev_frames // 3), max(1, own_frames // 3))
    return max(1, min(d, ceiling))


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
    # v9.5 SEAMLESS overlap model:
    #   start_frame  = VISUAL start (audio start minus the entrance overlap)
    #   audio_start_frame = AUDIO start on the narration track (sequential,
    #                   exactly the v8 position - narration never overlaps);
    #                   None = built by hand, fall back to start_frame
    #   overlap_in   = frames shared with the previous scene (live boundary)
    #   overlap_out  = frames shared with the next scene (live boundary)
    audio_start_frame: int | None = None
    overlap_in: int = 0
    overlap_out: int = 0

    @property
    def audio_start(self) -> int:
        """The narration track position (visual start when unknown)."""
        return self.start_frame if self.audio_start_frame is None else self.audio_start_frame

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass
class Boundary:
    """A live scene-to-scene seam rendered by the boundary stage."""

    index: int
    from_index: int
    to_index: int
    from_id: str
    to_id: str
    frames: int
    duration: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "from_index": self.from_index,
            "to_index": self.to_index,
            "from_id": self.from_id,
            "to_id": self.to_id,
            "frames": self.frames,
            "duration": self.duration,
        }


@dataclass
class Chunk:
    index: int
    scene_indices: list[int]
    scene_ids: list[str]
    start_frame: int
    end_frame: int
    frames: int
    duration: float
    # v9.5: ordered render units and the stages this chunk must keep alive.
    # units: {kind: "scene"|"boundary", from, to, frames, scene_id?, index?}
    units: list[dict[str, Any]] = field(default_factory=list)
    needs_scenes: list[str] = field(default_factory=list)



def compute_timeline(
    project: Project,
    voice_durations: dict[str, float] | None = None,
    voice_files: dict[str, str] | None = None,
) -> list[SceneTiming]:
    """Resolve scene durations and exact 60fps frame counts.

    v9.5: a boundary authored on scene i's transition (the boundary hook)
    overlaps scene i+1 by d frames: scene i+1's VISUAL start moves d frames
    earlier so the boundary stage composites both scenes. Narration keeps
    the sequential positions (audio_start_frame), so voice-overs never
    overlap and the caption slice math stays exact.
    """
    voice_durations = voice_durations or {}
    voice_files = voice_files or {}
    fps = project.fps
    scenes = list(project.scenes)

    # pass 1: per-scene frame counts (identical to the v8 model)
    raw_frames: list[int] = []
    durations: list[float] = []
    for scene in scenes:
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
        raw_frames.append(frames)
        durations.append(frames / fps)

    # pass 2 (v9.5): overlap counts - the boundary lives on scene i's
    # transition but its length may be clamped by EITHER neighbour.
    overlaps: list[int] = []  # overlaps[i] = boundary i -> i+1
    for i in range(len(scenes) - 1):
        nxt = scenes[i + 1]
        # boundary i->i+1 is driven by the NEXT scene's transition (its
        # authored entrance), so the hook/duration come from scene i+1.
        overlaps.append(boundary_frames_for(nxt, fps, raw_frames[i], raw_frames[i + 1]))
    overlaps.append(0)  # no boundary after the last scene

    timings: list[SceneTiming] = []
    audio_cursor = 0
    visual_cursor = 0
    for i, scene in enumerate(scenes):
        overlap_in = overlaps[i - 1] if i > 0 else 0
        # the PREVIOUS scene's update already moved the cursor to where
        # this scene's visuals begin (the boundary start), so no subtraction
        start_frame = visual_cursor
        vd = float(voice_durations.get(scene.id, 0.0))
        timings.append(
            SceneTiming(
                id=scene.id,
                index=i,
                start_frame=start_frame,
                frames=raw_frames[i],
                duration=durations[i],
                voice_offset=scene.lead_in,
                voice_duration=vd,
                narration=scene.narration,
                audio_file=voice_files.get(scene.id, ""),
                audio_start_frame=audio_cursor,
                overlap_in=overlap_in,
                overlap_out=overlaps[i],
            )
        )
        audio_cursor += raw_frames[i]
        # the next scene's visuals start where the boundary begins: this
        # scene's end minus the shared overlap frames
        visual_cursor = start_frame + raw_frames[i] - overlaps[i]
    return timings


def total_frames(timings: list[SceneTiming]) -> int:
    """Frames in the final video: the visual span of the whole timeline.

    v9.5: live boundaries share frames between two scenes, so the total is
    the span (last end - first start), not the naive sum.
    """
    if not timings:
        return 0
    return timings[-1].start_frame + timings[-1].frames


def scene_boundaries(project: Project, timings: list[SceneTiming]) -> list[Boundary]:
    """The live boundaries of a project in timeline order."""
    fps = project.fps
    out: list[Boundary] = []
    bi = 0
    for i in range(len(timings) - 1):
        d = timings[i].overlap_out
        if d <= 0:
            continue
        out.append(
            Boundary(
                index=bi,
                from_index=i,
                to_index=i + 1,
                from_id=timings[i].id,
                to_id=timings[i + 1].id,
                frames=d,
                duration=d / fps,
            )
        )
        bi += 1
    return out


def plan_chunks(timings: list[SceneTiming], fps: int, max_seconds: float, max_chunks: int) -> list[Chunk]:
    """Group whole scenes into render chunks (never split a scene).

    v9.5: a live boundary belongs to the chunk of the scene that FOLLOWS
    it, so the boundary and the incoming scene always render in one worker
    with both stages alive. Scene solo ranges exclude frames another unit
    already renders (its entrance overlap belongs to the boundary, its exit
    overlap belongs to the NEXT boundary).
    """
    if not timings:
        return []
    max_frames = max(1, int(round(max_seconds * fps)))

    # unit sizes in timeline order: [solo_0][bnd_0][solo_1][bnd_1]...
    def solo_frames(i: int) -> int:
        t = timings[i]
        return t.frames - t.overlap_out - (t.overlap_in if t.index > 0 else 0)

    groups: list[list[int]] = []  # scene indices per group
    cur: list[int] = []
    cur_frames = 0
    for i, t in enumerate(timings):
        # size of this scene if it starts a fresh group position: its solo
        # plus the boundary that precedes it when it is not the first scene.
        lead = timings[i - 1].overlap_out if (i > 0 and not cur) else 0
        size = solo_frames(i) + lead
        if cur and cur_frames + size > max_frames:
            groups.append(cur)
            cur, cur_frames = [], 0
        cur.append(i)
        cur_frames += solo_frames(i) + (t.overlap_out if i < len(timings) - 1 else 0)
    if cur:
        groups.append(cur)

    # Keep at most max_chunks chunks by merging the smallest neighbours.
    while len(groups) > max_chunks:
        best_i, best_sum = 0, float("inf")
        for i in range(len(groups) - 1):
            s = sum(timings[x].frames for g in (groups[i], groups[i + 1]) for x in g)
            if s < best_sum:
                best_i, best_sum = i, s
        groups[best_i : best_i + 2] = [groups[best_i] + groups[best_i + 1]]

    chunks: list[Chunk] = []
    for g in groups:
        units: list[dict[str, Any]] = []
        a = g[0]
        # the boundary entering the chunk's first scene rides along
        if a > 0 and timings[a].overlap_in > 0:
            units.append(
                {
                    "kind": "boundary",
                    "from": timings[a - 1].id,
                    "to": timings[a].id,
                    "from_index": a - 1,
                    "to_index": a,
                    "frames": timings[a].overlap_in,
                }
            )
        for i in g:
            units.append({"kind": "scene", "scene_index": i, "scene_id": timings[i].id,
                          "from_frame": timings[i].overlap_in if i > 0 else 0,
                          "to_frame": timings[i].frames - timings[i].overlap_out,
                          "frames": solo_frames(i)})
            if i < len(timings) - 1 and timings[i].overlap_out > 0 and (i + 1) in g:
                units.append(
                    {
                        "kind": "boundary",
                        "from": timings[i].id,
                        "to": timings[i + 1].id,
                        "from_index": i,
                        "to_index": i + 1,
                        "frames": timings[i].overlap_out,
                    }
                )
        frames = sum(u["frames"] for u in units)
        lead_bnd = units and units[0]["kind"] == "boundary"
        start = timings[a].start_frame if lead_bnd else timings[a].start_frame + timings[a].overlap_in
        last = timings[g[-1]]
        end = last.start_frame + last.frames - last.overlap_out
        needs: list[str] = []
        for u in units:
            if u["kind"] == "scene":
                if u["scene_id"] not in needs:
                    needs.append(u["scene_id"])
            else:
                for sid in (u["from"], u["to"]):
                    if sid not in needs:
                        needs.append(sid)
        chunks.append(
            Chunk(
                index=len(chunks),
                scene_indices=g,
                scene_ids=[timings[x].id for x in g],
                start_frame=start,
                end_frame=end,
                frames=frames,
                duration=frames / fps,
                units=units,
                needs_scenes=needs,
            )
        )
    # sanity: coverage is exact and contiguous
    assert chunks[0].start_frame == timings[0].start_frame
    assert chunks[-1].end_frame == timings[-1].start_frame + timings[-1].frames
    assert sum(c.frames for c in chunks) == total_frames(timings), (
        f"chunk frames {sum(c.frames for c in chunks)} != timeline {total_frames(timings)}"
    )
    return chunks


def build_audio_track(
    project: Project,
    timings: list[SceneTiming],
    out_path: Path,
    sample_rate: int = AUDIO_SR,
) -> Path:
    """Place each scene's narration on a single silent timeline.

    v9.5: narration always uses the SEQUENTIAL audio positions, so voices
    never collide even when their scenes visually overlap in a live
    boundary.
    """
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
        start = int(round((t.audio_start / fps + t.voice_offset) * sample_rate))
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
    boundaries: list[Boundary] | None = None,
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
    if boundaries is not None:
        write_json_atomic(
            bundle / "boundaries.json",
            {"count": len(boundaries), "boundaries": [b.as_dict() for b in boundaries]},
        )


def load_timeline(bundle: Path) -> tuple[dict, list[dict]]:
    data = json.loads((bundle / "timeline.json").read_text(encoding="utf-8"))
    return data, data["scenes"]


def load_chunks(bundle: Path) -> dict:
    return json.loads((bundle / "chunks.json").read_text(encoding="utf-8"))


def scene_frame_count(scene: Scene, timing: SceneTiming) -> int:
    return timing.frames
