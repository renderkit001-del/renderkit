#!/usr/bin/env python3
"""v7 e2e proof: render the showcase, verify sentence sync + auto layers, time it.

Renders examples/creative-depth-v7.json locally end to end (Kokoro TTS,
Whisper word captions, AI SFX with the auto sound design, auto transitions,
beatSwap panels), then proves:

1. the video is exactly 60fps 1920x1080 with a healthy A/V stream;
2. meta.json reports the auto sound design and the transition plan;
3. SENTENCE SYNC: at every sentence boundary the picture changes within the
   swap window (large pixel delta right after the boundary vs. just before),
   and inside a long sentence the picture is comparatively stable;
4. the auto whooshes exist on the mixed track (nonzero energy at each
   boundary in the 30Hz envelope around the whoosh window).

Writes proofs to /home/z/my-project/download/.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
OUT = Path("/home/z/my-project/download")
OUT.mkdir(parents=True, exist_ok=True)

EXAMPLE = ROOT / "examples" / "creative-depth-v7.json"
BUNDLE = ROOT / "bundle-v7-proof"
OUTDIR = ROOT / "proof-out-v7"


def sh(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd} failed: {proc.stderr[-500:]}")
    return proc.stdout


def frame_at(video: Path, t: float, out_png: Path) -> None:
    sh(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video),
        "-frames:v", "1", str(out_png)])


def changed_px(a: Path, b: Path, keep_bottom: float = 0.85) -> int:
    """Count pixels with a strong change (|delta| > 30), excluding the
    caption zone at the bottom. A sentence swap changes text strokes and
    panel content - a few thousand pixels of a 2M frame - while a static
    scene changes almost none, so the raw count separates them cleanly
    where a whole-frame mean would be diluted into noise."""
    from PIL import Image
    import numpy as np
    ia = np.asarray(Image.open(a).convert("RGB"), dtype=np.float32)
    ib = np.asarray(Image.open(b).convert("RGB"), dtype=np.float32)
    h = ia.shape[0]
    cut = int(h * keep_bottom)
    d = np.abs(ia[:cut] - ib[:cut]).mean(axis=2)
    return int((d > 30).sum())


def main() -> int:
    from renderkit.render import render_full

    t_start = time.time()
    print("== v7 e2e proof render ==")
    report = render_full(str(EXAMPLE), BUNDLE, OUTDIR)
    t_render = time.time() - t_start

    meta = json.loads((OUTDIR / "meta.json").read_text(encoding="utf-8"))
    video = Path(report["video"])

    print(f"\nrender wall time: {t_render:.1f}s")
    print(f"video: {video}  {meta['duration']}s  {meta['frames']} frames  "
          f"{meta['fps']}fps  {report['size_mb']}MB")
    print(f"prepare_ms={meta['prepare_ms']}  render_ms={meta['render_ms']}  "
          f"join_ms={meta['join_ms']}")

    # ---- checks -------------------------------------------------------------
    problems: list[str] = []

    # 1. stream health
    assert abs(meta["fps"] - 60) < 0.1, "fps must be 60"
    assert meta["width"] == 1920 and meta["height"] == 1080
    assert meta["acodec"], "narration track missing"

    # 2. auto layers in meta
    tr = meta.get("transitions") or {}
    if not tr.get("auto"):
        problems.append("meta.transitions.auto should be true")
    if len(tr.get("entrance_types") or []) != 6:
        problems.append(f"expected 6 entrance types, got {tr.get('entrance_types')}")
    sfx_auto = meta.get("sfx_auto") or 0
    if sfx_auto < 5:
        problems.append(f"auto sound design produced only {sfx_auto} events (need >= 5)")
    print(f"transition plan: {tr.get('entrance_types')}")
    print(f"auto sfx events: {sfx_auto}  manual sfx: {meta['sfx_count'] - sfx_auto}")

    # 3. sentence sync: the picture must change when each sentence starts.
    # Metric: count of strongly-changed pixels in the SCENE AREA (captions
    # excluded) right after the boundary vs just before it, and compare with
    # the change measured inside a sentence (hold). A working swap lights up
    # thousands of pixels; a static scene stays near zero.
    cues = json.loads((BUNDLE / "captions" / "cues.json").read_text(encoding="utf-8"))["cues"]
    timeline = json.loads((BUNDLE / "timeline.json").read_text(encoding="utf-8"))
    boundaries: list[float] = []
    last_sentence = None
    for c in cues:
        if c.get("sentence") != last_sentence and c.get("sentence") is not None:
            last_sentence = c["sentence"]
            boundaries.append(float(c["start"]))
    boundaries = [b for b in boundaries if b > 1.2 and b < meta["duration"] - 1.6]
    print(f"sentence boundaries to check: {[round(b, 2) for b in boundaries]}")

    import numpy as np
    swap_changes: list[int] = []
    hold_changes: list[int] = []
    for b in boundaries:
        f_before = OUT / "v7-sync-before.png"
        f_after = OUT / "v7-sync-after.png"
        f_hold = OUT / "v7-sync-hold.png"
        frame_at(video, b - 0.25, f_before)
        frame_at(video, b + 0.55, f_after)
        swap_changes.append(changed_px(f_before, f_after))
        frame_at(video, b + 1.4, f_hold)
        hold_changes.append(changed_px(f_after, f_hold))
    for f in (OUT / "v7-sync-before.png", OUT / "v7-sync-after.png", OUT / "v7-sync-hold.png"):
        f.unlink(missing_ok=True)

    swap_arr = np.array(swap_changes)
    hold_arr = np.array(hold_changes)
    print(f"changed px across sentence boundaries: mean={int(swap_arr.mean())} min={int(swap_arr.min())}")
    print(f"changed px inside a sentence (hold):   mean={int(hold_arr.mean())} max={int(hold_arr.max())}")
    SWAP_FLOOR = 3000  # ~0.25% of the scene area: any real visual event
    for i, n in enumerate(swap_changes):
        if n < SWAP_FLOOR:
            problems.append(
                f"boundary {i} at {boundaries[i]:.2f}s changed only {n}px of the scene area "
                f"(need >= {SWAP_FLOOR}): the visual did not follow the sentence"
            )
    if float(swap_arr.mean()) < 2.0 * max(1.0, float(hold_arr.max())):
        problems.append(
            f"boundary changes ({int(swap_arr.mean())}px) are not clearly stronger than "
            f"in-sentence motion ({int(hold_arr.max())}px)"
        )

    # 4. whoosh energy on the mixed track around each scene boundary
    import soundfile as sf
    audio, sr = sf.read(str(BUNDLE / "audio" / "narration.wav"), dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    scene_starts = [s["start_seconds"] for s in timeline["scenes"][1:]]  # interior boundaries
    for b in scene_starts:
        lo = max(0, int((b - 0.15) * sr))
        hi = min(len(audio), int((b + 0.45) * sr))
        if hi <= lo:
            continue
        energy = float(np.sqrt(np.mean(audio[lo:hi] ** 2)))
        if energy < 0.003:
            problems.append(f"no whoosh energy around the scene boundary at {b:.2f}s ({energy:.4f})")
        else:
            print(f"whoosh energy at {b:5.2f}s: {energy:.3f}")

    # ---- proofs to download/ -------------------------------------------------
    import shutil
    shutil.copy2(video, OUT / "v7-creative-depth-proof.mp4")
    shutil.copy2(OUTDIR / "poster.jpg", OUT / "v7-proof-poster.jpg")
    frame_at(video, min(1.0, meta["duration"] / 2), OUT / "v7-proof-mid.png")
    frames_dir = OUT / "v7-proof-frames"
    frames_dir.mkdir(exist_ok=True)
    for i, b in enumerate(boundaries[:4]):
        frame_at(video, b + 0.55, frames_dir / f"boundary-{i}.png")
    summary = {
        "ok": not problems,
        "problems": problems,
        "render_wall_s": round(t_render, 1),
        "prepare_ms": meta["prepare_ms"],
        "render_ms": meta["render_ms"],
        "join_ms": meta["join_ms"],
        "duration_s": meta["duration"],
        "frames": meta["frames"],
        "size_mb": report["size_mb"],
        "transition_types": tr.get("entrance_types"),
        "sfx_auto": sfx_auto,
        "sfx_manual": meta["sfx_count"] - sfx_auto,
        "caption_cues": meta["caption_cues"],
        "boundary_changed_px": [int(x) for x in swap_changes],
        "hold_changed_px": [int(x) for x in hold_changes],
        "boundaries": [round(b, 2) for b in boundaries],
    }
    (OUT / "v7-proof-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nsummary:", json.dumps(summary, indent=2)[:900])
    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print(" -", p)
        return 1
    print("\nv7 e2e proof: ALL GREEN")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
