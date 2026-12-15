"""Static gallery builder: merge rendered videos into the Pages index.json."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

from .config import human_duration, now_iso, write_json_atomic

MAX_VIDEO_MB = 90  # GitHub Pages hard file limit is 100 MB


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def index_path(pages: Path) -> Path:
    return pages / "media" / "index.json"


def load_index(pages: Path) -> dict[str, Any]:
    p = index_path(pages)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"updated_at": now_iso(), "videos": [], "stats": {"count": 0, "total_seconds": 0}}


def save_index(pages: Path, index: dict[str, Any]) -> None:
    videos = sorted(index.get("videos", []), key=lambda v: v.get("created_at", ""), reverse=True)
    index["videos"] = videos
    index["stats"] = {
        "count": len(videos),
        "total_seconds": round(sum(float(v.get("duration") or 0) for v in videos), 2),
    }
    index["updated_at"] = now_iso()
    write_json_atomic(index_path(pages), index)


def init_pages(pages: Path, gallery_src: Path) -> Path:
    """Create/refresh the static gallery UI inside the pages directory."""
    pages.mkdir(parents=True, exist_ok=True)
    for item in gallery_src.iterdir():
        if item.name in ("index.html", "style.css", "app.js", "favicon.svg"):
            dest = pages / item.name
            if item.is_file():
                shutil.copy2(item, dest)
            else:
                shutil.copytree(item, dest, dirs_exist_ok=True)
    (pages / "media").mkdir(parents=True, exist_ok=True)
    if not index_path(pages).exists():
        save_index(pages, load_index(pages))
    return pages


def entry_from_meta(
    meta: dict[str, Any],
    *,
    poster: str,
    video_url: str,
    captions_url: str,
    srt_url: str,
    download_url: str,
    instabox: dict[str, Any] | None = None,
) -> dict[str, Any]:
    duration = float(meta.get("duration") or 0)
    return {
        "id": meta["id"],
        "title": meta.get("title") or meta["id"],
        "description": meta.get("description", ""),
        "tags": meta.get("tags", []),
        "orientation": meta.get("orientation", "horizontal"),
        "width": int(meta.get("width") or 0),
        "height": int(meta.get("height") or 0),
        "fps": int(meta.get("fps") or 60),
        "duration": round(duration, 2),
        "duration_label": human_duration(duration),
        "created_at": meta.get("created_at") or now_iso(),
        "scene_count": meta.get("scene_count", 0),
        "voice": meta.get("voice", ""),
        "model": meta.get("model", ""),
        "render_ms": meta.get("render_ms", 0),
        "bytes": int(meta.get("bytes") or 0),
        "sha256": meta.get("sha256", ""),
        "poster": poster,
        "video_url": video_url,
        "captions_url": captions_url,
        "srt_url": srt_url,
        "download_url": download_url,
        "instabox": instabox,
        "release_tag": meta.get("release_tag", ""),
    }


def add_video(
    pages: Path,
    meta: dict[str, Any],
    video: Path | None,
    poster: Path | None,
    vtt: Path | None,
    srt: Path | None,
    release_url: str = "",
    instabox: dict[str, Any] | None = None,
    max_video_mb: float = MAX_VIDEO_MB,
) -> dict[str, Any]:
    """Copy one rendered video into pages and merge its index entry."""
    media = pages / "media" / meta["id"]
    media.mkdir(parents=True, exist_ok=True)
    video_url = ""
    if video and video.exists():
        size_mb = video.stat().st_size / 1e6
        if size_mb <= max_video_mb:
            shutil.copy2(video, media / "video.mp4")
            video_url = f"media/{meta['id']}/video.mp4"
        else:
            video_url = release_url
    if poster and poster.exists():
        shutil.copy2(poster, media / "poster.jpg")
    if vtt and vtt.exists():
        shutil.copy2(vtt, media / "captions.vtt")
    if srt and srt.exists():
        shutil.copy2(srt, media / "captions.srt")
    (media / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    entry = entry_from_meta(
        meta,
        poster=f"media/{meta['id']}/poster.jpg",
        video_url=video_url,
        captions_url=f"media/{meta['id']}/captions.vtt",
        srt_url=f"media/{meta['id']}/captions.srt",
        download_url=release_url or video_url,
        instabox=instabox,
    )
    index = load_index(pages)
    index["videos"] = [v for v in index.get("videos", []) if v.get("id") != entry["id"]]
    index["videos"].append(entry)
    save_index(pages, index)
    return entry


def add_video_from_dir(
    pages: Path,
    meta: dict[str, Any],
    output_dir: Path,
    release_url: str = "",
    instabox: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return add_video(
        pages,
        meta,
        output_dir / "video.mp4",
        output_dir / "poster.jpg",
        output_dir / "captions.vtt",
        output_dir / "captions.srt",
        release_url=release_url,
        instabox=instabox,
    )


def stats(index: dict[str, Any]) -> dict[str, Any]:
    videos = index.get("videos", [])
    total = sum(float(v.get("duration") or 0) for v in videos)
    return {
        "count": len(videos),
        "total_seconds": round(total, 2),
        "vertical": sum(1 for v in videos if v.get("orientation") == "vertical"),
        "horizontal": sum(1 for v in videos if v.get("orientation") == "horizontal"),
    }
