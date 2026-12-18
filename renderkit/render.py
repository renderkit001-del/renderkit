"""Render orchestrator: prepare bundle, render chunks, join and publish assets."""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .assets import prepare_assets, prepare_images
from .audiofx import write_band_envelope
from .browser import render_chunk as render_browser_chunk
from .captions import build_project_cues
from .config import LOG, ensure_dir, now_iso, write_json_atomic
from .encode import (
    VideoEncoder,  # noqa: F401  (re-exported for custom renderers)
    concat_segments,
    extract_gif,
    extract_hover,
    extract_poster,
    mux_audio,
    probe_video,
)
from .gallery import MAX_VIDEO_MB
from .spec import Project, load_project
from .timeline import (
    build_audio_track,
    compute_timeline,
    plan_chunks,
    scene_boundaries,
    total_frames,
    write_timing_files,
)
from .transitions import transitions_summary
from .motion import motion_summary
from .voice import resolve_scene_audio
from . import emotion as emotion_layer


def _progress_default(data: dict[str, Any]) -> None:
    print(json.dumps({"event": "progress", **data}, ensure_ascii=False), flush=True)


def prepare(
    project_source: str | Path | dict,
    bundle: Path,
    *,
    max_chunk_seconds: float | None = None,
    max_chunks: int | None = None,
    image_workers: int | None = None,
    force_images: bool = False,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Resolve images, voice, timing, captions, audio and the chunk plan."""
    progress = progress or _progress_default
    t0 = time.time()
    project = load_project(project_source)
    if max_chunk_seconds:
        project.render.max_chunk_seconds = max_chunk_seconds
    if max_chunks:
        project.render.max_chunks = max_chunks
    if image_workers:
        project.render.image_workers = image_workers
    bundle = ensure_dir(Path(bundle))
    ensure_dir(bundle / "audio" / "scenes")
    ensure_dir(bundle / "captions")

    progress({"stage": "prepare", "phase": "start", "project": project.id, "scenes": len(project.scenes)})

    images = prepare_images(project, bundle, workers=image_workers, force=force_images)
    prepare_assets(project, bundle)
    placeholders = sum(1 for scene in images.values() for e in scene.values() if e.get("placeholder"))
    progress({"stage": "prepare", "phase": "images", "count": sum(len(v) for v in images.values()), "placeholders": placeholders})

    voice_files: dict[str, Path] = {}
    voice_durations: dict[str, float] = {}
    voice_sources: dict[str, str] = {}
    for scene in project.scenes:
        path, dur, source = resolve_scene_audio(project, scene, bundle / "audio" / "scenes")
        voice_sources[scene.id] = source
        if path:
            voice_files[scene.id] = path
            voice_durations[scene.id] = dur
        LOG.info("voice %s: %s %.2fs", scene.id, source, dur)
    progress({"stage": "prepare", "phase": "voice", "files": len(voice_files)})

    timings = compute_timeline(project, voice_durations, {k: str(v) for k, v in voice_files.items()})
    chunks = plan_chunks(
        timings,
        project.fps,
        project.render.max_chunk_seconds,
        project.render.max_chunks,
    )

    # v7 auto sound design: whooshes into every boundary, an opening impact
    # and a closing riser - synthesized into the working project BEFORE the
    # track is built so auto events flow through the same generation, cache
    # and mixing path as manually placed ones. Manual events always win.
    auto_sfx_count = 0
    if project.sound and project.sound.auto:
        from .sfx import auto_sfx_events

        extra = auto_sfx_events(project, timings)
        auto_sfx_count = len(extra)
        if extra:
            project = project.model_copy(update={"sfx": list(project.sfx) + extra})
            LOG.info("auto sound design: %d events", auto_sfx_count)

    # The bundle's project.json is the source of truth for chunk renders
    # (local and CI alike); write it after the auto sound design is in the
    # sfx list so every worker sees the same events.
    write_json_atomic(bundle / "project.json", project.model_dump(mode="json"))

    build_audio_track(project, timings, bundle / "audio" / "narration.wav")
    sfx_files: dict[str, tuple[Path, float]] = {}
    if project.sfx:
        from .sfx import generate_project_sfx, mix_into_track
        import soundfile as sf

        sfx_files = generate_project_sfx(project, bundle)
        audio, sr = sf.read(str(bundle / "audio" / "narration.wav"), dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        mixed = mix_into_track(audio, project.sfx, sfx_files, sr)
        sf.write(str(bundle / "audio" / "narration.wav"), mixed, sr, subtype="PCM_16")
        LOG.info("mixed %d sfx events into the narration track", len(sfx_files))
    write_timing_files(bundle, timings, chunks, project.fps, scene_boundaries(project, timings))
    # Audio-reactivity envelope from the final mixed track (narration + SFX);
    # scenes read it as rk.audio.level(t)/bands(t) and the --rk-a-* CSS vars.
    audio_reactive = write_band_envelope(bundle / "audio" / "narration.wav", bundle / "audio-bands.js")
    progress({"stage": "prepare", "phase": "timeline", "frames": total_frames(timings), "chunks": len(chunks), "audio_reactive": audio_reactive})

    caption_info = build_project_cues(project, timings, voice_files, bundle)
    progress({"stage": "prepare", "phase": "captions", "cues": len(caption_info["cues"])})

    # v8: score every script sentence with the 28-emotion model (keyless,
    # fail-soft). The moods feed rk.emotion in every stage, the CSS mood
    # vars and - via the arc - the AI background music below.
    emotions_data: dict[str, Any] = {"available": False}
    emo_t0 = time.time()
    try:
        emotions_data = emotion_layer.project_emotions(
            project,
            caption_info["cues"],
            [
                {"start_frame": t.start_frame, "frames": t.frames}
                for t in timings
            ],
            project.captions.html,
        )
    except Exception as e:  # noqa: BLE001 - the emotion layer never blocks
        LOG.warning("emotion layer failed (%s); continuing without it", e)
        emotions_data = {"available": False, "error": str(e), "scenes": {}}
    emotion_layer.write_emotions(bundle, emotions_data)
    scored_count = len(emotions_data.get("arc") or [])
    LOG.info(
        "emotion layer: available=%s sentences=%d in %.1fs",
        emotions_data.get("available"), scored_count, time.time() - emo_t0,
    )
    progress({"stage": "prepare", "phase": "emotion", "available": bool(emotions_data.get("available")), "sentences": scored_count})

    total = total_frames(timings) / project.fps
    scene_spans = {
        t.id: (t.start_frame / project.fps, t.end_frame / project.fps) for t in timings
    }

    music_file = None
    bgm_info: dict[str, Any] | None = None
    if project.bgm_tracks:
        # v9: multi-BGM storytelling - each track scores its own act of the
        # story (its scenes' dominant emotion or its pinned mood) and the
        # engine mixes them with equal-power crossfades into one music.wav.
        # Fail-soft per track: a broken act is skipped, never fatal.
        from .bgm import compose_bgm_tracks

        bgm_t0 = time.time()
        bgm_info = compose_bgm_tracks(project, emotions_data, scene_spans, total, bundle / "audio")
        if bgm_info:
            music_file = Path(bgm_info["wav"])
            LOG.info(
                "multi-BGM ready in %.1fs: %d tracks -> %s",
                time.time() - bgm_t0, len(bgm_info.get("tracks") or []), music_file,
            )
        progress({"stage": "prepare", "phase": "bgm", "ok": bool(bgm_info), "tracks": len((bgm_info or {}).get("tracks") or [])})
    elif project.music and project.music.source:
        if project.music.is_ai:
            # v8: AI background music - the midi-model composes a track
            # conditioned on the script's emotion arc (or music.mood/params),
            # deterministically from the seed. Fail-soft: a broken model
            # never breaks the render, music is just skipped.
            from .bgm import compose_bgm

            bgm_path = bundle / "audio" / "music.wav"
            bgm_t0 = time.time()
            bgm_info = compose_bgm(project, emotions_data, total, bgm_path)
            if bgm_info:
                music_file = bgm_path
                LOG.info("AI BGM ready in %.1fs: %s", time.time() - bgm_t0, bgm_path)
            progress({"stage": "prepare", "phase": "bgm", "ok": bool(bgm_info)})
        else:
            music_file = _resolve_music(project.music.source, bundle / "audio")
            if music_file:
                LOG.info("music: %s", music_file)

    # v8: release the AI models now - chunk rendering never needs them and
    # resident ONNX sessions would only steal memory from Chromium.
    try:
        emotion_layer.release_models()
        if bgm_info is not None or (project.music and project.music.is_ai):
            import gc

            from . import bgm as bgm_layer

            try:
                from bgm import pipeline as _bgm_pipeline

                _bgm_pipeline._model = None
            except Exception:  # noqa: BLE001
                pass
            bgm_layer = None
            gc.collect()
    except Exception as e:  # noqa: BLE001 - never block the render
        LOG.debug("model release skipped: %s", e)

    meta = {
        "id": project.id,
        "title": project.title,
        "description": project.description,
        "tags": project.tags,
        "orientation": project.orientation,
        "width": project.width,
        "height": project.height,
        "fps": project.fps,
        "frames": total_frames(timings),
        "duration": round(total, 3),
        "scene_count": len(project.scenes),
        "scenes": [{"id": t.id, "duration": round(t.duration, 3), "frames": t.frames, "voice": voice_sources.get(t.id, "none")} for t in timings],
        "voice": project.voice.voice if project.voice.provider == "kokoro" else "silent",
        "voice_provider": project.voice.provider,
        "model": "code",
        "image_provider_counts": _provider_counts(images),
        "audio_reactive": audio_reactive,
        "whisper_model": project.render.whisper_model,
        "caption_cues": len(caption_info["cues"]),
        "caption_modes": caption_info["scenes"],
        "placeholders": placeholders,
        "chunks": len(chunks),
        "chunk_plan": [{"index": c.index, "scenes": c.scene_ids, "frames": c.frames, "duration": round(c.duration, 2)} for c in chunks],
        "music": bool(music_file),
        "music_source": (
            ("ai-tracks" if any(t.is_ai for t in project.bgm_tracks) else "tracks")
            if project.bgm_tracks
            else ("ai" if (project.music and project.music.is_ai) else (project.music.source if project.music else ""))
        ),
        "bgm": bgm_info,
        "emotion": emotion_layer.emotion_summary(emotions_data),
        "sfx_count": len(sfx_files),
        "sfx_auto": auto_sfx_count,
        "transitions": transitions_summary(project),
        "motion": motion_summary(project),
        "created_at": now_iso(),
        "started_at": now_iso(),
        "prepare_ms": int((time.time() - t0) * 1000),
    }
    write_json_atomic(bundle / "meta.json", meta)
    progress({"stage": "prepare", "phase": "done", "duration": round(total, 2), "ms": meta["prepare_ms"]})
    return meta


def _provider_counts(images: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for scene in images.values():
        for entry in scene.values():
            p = entry.get("provider", "?")
            counts[p] = counts.get(p, 0) + 1
    return counts


def _resolve_music(source: str, audio_dir: Path) -> Path | None:
    from .config import download_to_temp, is_url

    audio_dir.mkdir(parents=True, exist_ok=True)
    if is_url(source):
        suffix = Path(source.split("?")[0]).suffix or ".mp3"
        tmp = download_to_temp(source, suffix=suffix)
        dest = audio_dir / f"music{suffix}"
        shutil.move(str(tmp), dest)
        return dest
    src = Path(source)
    if src.exists():
        dest = audio_dir / f"music{src.suffix or '.mp3'}"
        shutil.copy2(src, dest)
        return dest
    LOG.warning("music source not found: %s", source)
    return None


def render_chunk(
    bundle: Path | str,
    chunk_index: int,
    out_path: Path | str,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    return render_browser_chunk(Path(bundle), chunk_index, Path(out_path), progress=progress)


def join(
    bundle: Path | str,
    segments_dir: Path | str,
    out_dir: Path | str,
    *,
    release_tag: str = "",
    instabox: dict[str, Any] | None = None,
    keep_segments: bool = True,
) -> dict[str, Any]:
    """Concat chunks, mux narration, extract poster, write report + gallery meta."""
    t0 = time.time()
    bundle = Path(bundle)
    segments_dir = Path(segments_dir)
    out_dir = Path(out_dir)
    project = load_project(bundle / "project.json")
    meta = json.loads((bundle / "meta.json").read_text(encoding="utf-8"))
    chunks = json.loads((bundle / "chunks.json").read_text(encoding="utf-8"))["chunks"]
    expected = len(chunks)

    segments = sorted(segments_dir.glob("segment-*.mp4"))
    if len(segments) != expected:
        found = [p.name for p in segments]
        raise RuntimeError(f"expected {expected} segments, found {len(segments)}: {found}")
    segments.sort(key=lambda p: int(p.stem.split("-")[-1]))

    out_dir = ensure_dir(out_dir)
    work = ensure_dir(out_dir / "work")
    concat = work / "concat.mp4"
    concat_segments(segments, concat, project.fps, project.render)

    audio = bundle / "audio" / "narration.wav"
    music = None
    # Only real audio formats: the audio dir also carries non-music siblings
    # (the AI BGM's composition.mid inspection copy) that ffmpeg cannot read.
    audio_exts = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".aiff", ".opus"}
    music_files = sorted(
        (p for p in (bundle / "audio").glob("music.*") if p.suffix.lower() in audio_exts),
        key=lambda p: p.suffix.lower() != ".wav",  # prefer wav when present
    )
    if music_files:
        music = music_files[0]
    video = out_dir / "video.mp4"
    if project.bgm_tracks:
        # v9 multi-BGM: volume, act fades and crossfades are already baked
        # into music.wav by the mixer, so the mux must not re-fade it.
        mux_audio(
            concat,
            audio if audio.exists() else None,
            video,
            duration=float(meta["duration"]),
            music=music,
            music_volume=1.0,
            fade_in=0.0,
            fade_out=0.0,
        )
    else:
        mux_audio(
            concat,
            audio if audio.exists() else None,
            video,
            duration=float(meta["duration"]),
            music=music,
            music_volume=project.music.volume if project.music else 0.12,
            fade_in=project.music.fade_in if project.music else 1.0,
            fade_out=project.music.fade_out if project.music else 2.0,
        )
    info = probe_video(video)
    if info["fps"] and abs(info["fps"] - project.fps) > 0.1:
        raise RuntimeError(f"final fps {info['fps']} != requested {project.fps}")
    if info["width"] and info["width"] != project.width:
        raise RuntimeError(f"final width {info['width']} != {project.width}")

    poster = extract_poster(video, out_dir / "poster.jpg", at_seconds=min(1.0, float(meta["duration"]) / 2))
    gif = extract_gif(video, out_dir / "preview.gif", start=min(1.0, float(meta["duration"]) / 2), duration=1.6)
    # Instant-load hover preview for gallery cards: tiny, muted, 480px, 30fps.
    # Full 60fps 1080p files were slow to start scrubbing, which read as
    # "laggy" cards; the hover clip fixes that without touching the master.
    hover = extract_hover(video, out_dir / "hover.mp4", duration=float(meta["duration"]))
    captions_written = False
    for name in ("captions.vtt", "captions.srt"):
        src = bundle / "captions" / name
        dest = out_dir / name
        # Zero-byte tracks are invalid and GitHub refuses to upload them as
        # release assets, so they are never copied into the output directory.
        if src.exists() and src.stat().st_size:
            shutil.copy2(src, dest)
            captions_written = True
        else:
            dest.unlink(missing_ok=True)

    size = video.stat().st_size
    import datetime as _dt

    try:
        started = _dt.datetime.fromisoformat(str(meta.get("started_at") or meta.get("created_at")).replace("Z", "+00:00"))
        total_ms = int((_dt.datetime.now(_dt.timezone.utc) - started).total_seconds() * 1000)
    except Exception:  # noqa: BLE001
        total_ms = int(meta.get("prepare_ms", 0) or 0) + int((time.time() - t0) * 1000)
    meta.update(
        {
            "bytes": size,
            "render_ms": total_ms,
            "total_ms": total_ms,
            "sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
            "fps": info["fps"] or project.fps,
            "vcodec": info["vcodec"],
            "acodec": info["acodec"],
            "release_tag": release_tag,
            "rendered_at": now_iso(),
            "join_ms": int((time.time() - t0) * 1000),
            "fits_pages": size <= MAX_VIDEO_MB * 1e6,
            "has_captions": captions_written,
            "video_url_mode": "pages" if size <= MAX_VIDEO_MB * 1e6 else "release",
        }
    )
    write_json_atomic(out_dir / "meta.json", meta)
    write_json_atomic(bundle / "meta.json", meta)
    report = {
        "ok": True,
        "video": str(video),
        "poster": str(poster),
        "gif": str(gif) if gif else None,
        "hover": str(hover) if hover else None,
        "duration": float(meta["duration"]),
        "frames": int(meta["frames"]),
        "fps": info["fps"] or project.fps,
        "width": info["width"],
        "height": info["height"],
        "bytes": size,
        "size_mb": round(size / 1e6, 2),
        "vcodec": info["vcodec"],
        "acodec": info["acodec"],
        "chunks": expected,
        "segments": [str(s) for s in segments],
        "join_ms": meta["join_ms"],
        "total_ms": total_ms,
        "instabox": instabox,
    }
    write_json_atomic(out_dir / "report.json", report)
    LOG.info(
        "join done: %s %.1fs %sx%s %sfps %.1fMB",
        video.name, float(meta["duration"]), info["width"], info["height"], info["fps"], size / 1e6,
    )
    if not keep_segments:
        for s in segments:
            s.unlink(missing_ok=True)
    shutil.rmtree(work, ignore_errors=True)
    return report


def _plan_chunk_workers(chunk_count: int, requested: int | None) -> int:
    """Resolve the parallel chunk plan. Default (None) = 1 = sequential,
    the byte-verified path. Explicit values are capped by the chunk count."""
    workers = requested or 1
    return max(1, min(workers, max(1, chunk_count)))


def render_full(
    project_source: str | Path | dict,
    bundle: Path,
    out_dir: Path,
    *,
    force_images: bool = False,
    chunk_workers: int | None = None,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Single-machine render: prepare, render the chunks, join.

    Default is sequential: re-renders are byte-identical (the v6 determinism
    contract). ``chunk_workers`` (or ``project.render.chunk_workers``) opts
    into rendering independent chunks in parallel for wall time; under heavy
    CPU contention Chromium's compositor can rasterize a few caption-blur
    pixels differently, so byte-identical reruns are only guaranteed on the
    default path. The CI/Actions path renders each chunk on an isolated
    runner and keeps full parallelism either way.
    """
    progress = progress or _progress_default
    bundle = Path(bundle)
    meta = prepare(project_source, bundle, force_images=force_images, progress=progress)
    chunks = json.loads((bundle / "chunks.json").read_text(encoding="utf-8"))["chunks"]
    seg_dir = ensure_dir(Path(bundle) / "segments")

    project = load_project(bundle / "project.json")
    workers = _plan_chunk_workers(len(chunks), chunk_workers or project.render.chunk_workers)
    if workers == 1:
        for chunk in chunks:
            progress({"stage": "render", "chunk": chunk["index"], "total_chunks": len(chunks)})
            render_chunk(bundle, chunk["index"], seg_dir / f"segment-{chunk['index']:03d}.mp4", progress=progress)
    else:
        LOG.info("rendering %d chunks with %d parallel browsers", len(chunks), workers)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {}
            for chunk in chunks:
                idx = chunk["index"]
                progress({"stage": "render", "chunk": idx, "total_chunks": len(chunks), "queued": True})
                futures[idx] = pool.submit(
                    render_chunk, bundle, idx, seg_dir / f"segment-{idx:03d}.mp4", None)
            first_error: BaseException | None = None
            for idx in sorted(futures):
                try:
                    futures[idx].result()
                except BaseException as exc:  # noqa: BLE001 - re-raised below
                    if first_error is None:
                        first_error = exc
            if first_error is not None:
                raise first_error
    report = join(bundle, seg_dir, out_dir)
    progress({"stage": "done", "video": report["video"]})
    return report
