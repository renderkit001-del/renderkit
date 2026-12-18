"""Static gallery builder: merge rendered videos into the Pages index.json."""
from __future__ import annotations

import time as _time  # module-level: retry backoff uses it in nested closures
import datetime as dt
import hashlib
import json
import random as _random  # v9: jittered gallery retry backoff

# v9.5: deadline-bounded exponential retry backoff. The v9 linear ramp
# (2 + attempt seconds) held a persistently failing publish hostage for
# ~15 minutes per loop; real gh-pages contention resolves in a handful of
# attempts, so backoff grows fast and stops at a wall-clock window.
_RETRY_T0 = [0.0]


def _is_too_large(e: Exception) -> bool:
    """A permanent 422: GitHub rejects the blob itself ('too large to be
    processed'). Lock/create races carry different messages - those stay
    retryable."""
    return "too large" in str(e).lower()


def _deadline(seconds: float) -> float:
    """(Re)start the shared retry window; returns its absolute deadline."""
    now = _time.time()
    if not _RETRY_T0[0] or now - _RETRY_T0[0] > 300:
        _RETRY_T0[0] = now
    return _RETRY_T0[0] + seconds


def _retry_sleep(attempt: int, deadline: float) -> bool:
    """Sleep min(5, 0.5 * 1.6**attempt) + jitter; False when out of time."""
    if _time.time() >= deadline:
        return False
    _time.sleep(min(5.0, 0.5 * (1.6 ** attempt)) + _random.random() * 0.3)
    return _time.time() < deadline

from .gallery_index import ensure_manifest, insert_entry, page_path
import os
import shutil
from pathlib import Path
from typing import Any

from .config import LOG, human_duration, now_iso, write_json_atomic

# The gh-pages copy is pushed through the GitHub Contents API, which rejects
# blobs above ~40 MB ("Sorry, the file is too large to be processed") and starts
# timing out on large base64 bodies well before that. Anything bigger is served
# from the release asset instead, so a long film still gets a gallery entry.
MAX_EMBED_MB = 10.0
MAX_VIDEO_MB = MAX_EMBED_MB  # kept for callers that still import the old name
# Status codes that mean "this blob is too big for the Contents API".
_TOO_LARGE_STATUSES = (403, 413, 422)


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
        # v9: the emotion layer and BGM decisions are now first-class gallery
        # facts - anyone can verify the 28-emotion model actually ran (or
        # see why it was skipped) and what music each act got.
        "emotion": meta.get("emotion") or {},
        "bgm": meta.get("bgm") or {},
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
    hover: Path | None = None,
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
    hover_url = ""
    if hover and hover.exists() and hover.stat().st_size:
        shutil.copy2(hover, media / "hover.mp4")
        hover_url = f"media/{meta['id']}/hover.mp4"
    copied: dict[str, str] = {}
    for src, name in ((vtt, "captions.vtt"), (srt, "captions.srt")):
        if src and src.exists() and src.stat().st_size:
            shutil.copy2(src, media / name)
            copied[name] = f"media/{meta['id']}/{name}"
    (media / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    entry = entry_from_meta(
        meta,
        poster=f"media/{meta['id']}/poster.jpg",
        video_url=video_url,
        captions_url=copied.get("captions.vtt", ""),
        srt_url=copied.get("captions.srt", ""),
        download_url=release_url or video_url,
        instabox=instabox,
    )
    entry["hover"] = hover_url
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
        hover=output_dir / "hover.mp4",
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


def publish_entry_to_github(
    repo: str,
    token: str,
    meta: dict[str, Any],
    media_dir: Path,
    release_url: str,
    instabox: dict[str, Any] | None = None,
    *,
    ui_dir: Path | None = None,
    max_video_mb: float = MAX_VIDEO_MB,
) -> dict[str, Any]:
    """Publish a rendered video straight to the gh-pages branch through the GitHub API.

    No git checkout, no force push: every file is a Contents API PUT and the
    index update is a read-merge-write with retries, so concurrent renders merge
    instead of overwriting each other.
    """
    import base64

    from . import github as g

    media_dir = Path(media_dir)
    g.ensure_branch(repo, "gh-pages", token)

    def get(path: str):
        return g._request("GET", f"/repos/{repo}/contents/{path}?ref=gh-pages", token=token, ok_statuses=(200, 404))

    def put(path: str, data: bytes, message: str) -> None:
        body: dict[str, Any] = {"message": message, "content": base64.b64encode(data).decode(), "branch": "gh-pages"}
        for attempt in range(60):
            if attempt and not _retry_sleep(attempt, _deadline(120)):
                raise g.GitHubError(409, "gallery publish retry window elapsed")
            existing = get(path)
            if existing.status_code == 200:
                body["sha"] = existing.json()["sha"]
            try:
                g._request("PUT", f"/repos/{repo}/contents/{path}", token=token, json_body=body)
                return
            except g.GitHubError as e:
                if e.status == 422 and _is_too_large(e):
                    raise  # permanent: the blob is rejected, retrying cannot help
                if e.status in (409, 422) and attempt < 59:
                    # 409 = ref moved; 422 = file appeared between get and put
                    continue
                raise

    def get_json(path: str):
        existing = get(path)
        if existing.status_code != 200:
            return None, None
        info = existing.json()
        try:
            value = json.loads(base64.b64decode(info["content"]).decode("utf-8"))
        except Exception:  # noqa: BLE001
            return None, info.get("sha")
        return value, info.get("sha")

    def put_json(path: str, value: Any, message: str) -> None:
        body: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")).decode(),
            "branch": "gh-pages",
        }
        for attempt in range(60):
            if attempt and not _retry_sleep(attempt, _deadline(120)):
                raise g.GitHubError(409, "gallery index retry window elapsed")
            _, sha = get_json(path)
            if sha:
                body["sha"] = sha
            try:
                g._request("PUT", f"/repos/{repo}/contents/{path}", token=token, json_body=body)
                return
            except g.GitHubError as e:
                if e.status == 422 and _is_too_large(e):
                    raise  # permanent: the blob is rejected, retrying cannot help
                if e.status in (409, 422) and attempt < 59:
                    # 409 = ref moved; 422 = file appeared between get and put
                    continue
                raise

    if ui_dir:
        for name in ("index.html", "style.css", "app.js", "favicon.svg"):
            src = Path(ui_dir) / name
            if src.exists():
                put(name, src.read_bytes(), f"gallery: update {name}")

    media_prefix = f"media/{meta['id']}"
    video_path = media_dir / "video.mp4"
    video_url = release_url
    if video_path.exists() and video_path.stat().st_size <= max_video_mb * 1e6:
        try:
            put(f"{media_prefix}/video.mp4", video_path.read_bytes(), f"gallery: video {meta['id']}")
            video_url = f"{media_prefix}/video.mp4"
        except g.GitHubError as e:
            # A big blob can fail even below the documented limit. Keep the entry
            # and point it at the release asset rather than losing the publish.
            if e.status not in _TOO_LARGE_STATUSES:
                raise
            LOG.warning(
                "gallery: video %s rejected by the Contents API (%s); serving the release asset",
                meta["id"],
                e.status,
            )
            video_url = release_url
    if not video_url:
        raise RuntimeError(
            f"video {meta['id']} is too large to embed in gh-pages and no release URL was given"
        )
    hover_url = ""
    hover_path = media_dir / "hover.mp4"
    if hover_path.exists() and hover_path.stat().st_size:
        try:
            put(f"{media_prefix}/hover.mp4", hover_path.read_bytes(), f"gallery: hover {meta['id']}")
            hover_url = f"{media_prefix}/hover.mp4"
        except g.GitHubError as e:  # noqa: BLE001 - hover preview is optional
            LOG.warning("gallery: hover upload skipped for %s (%s)", meta["id"], e.status)
    for name, filename in (("poster.jpg", "poster.jpg"), ("captions.vtt", "captions.vtt"), ("captions.srt", "captions.srt")):
        src = media_dir / filename
        if src.exists() and src.stat().st_size:
            put(f"{media_prefix}/{filename}", src.read_bytes(), f"gallery: {filename} {meta['id']}")
    meta_src = media_dir / "meta.json"
    if meta_src.exists():
        put(f"{media_prefix}/meta.json", meta_src.read_bytes(), f"gallery: meta {meta['id']}")

    entry = entry_from_meta(
        meta,
        poster=f"{media_prefix}/poster.jpg",
        video_url=video_url,
        captions_url=f"{media_prefix}/captions.vtt",
        srt_url=f"{media_prefix}/captions.srt",
        download_url=release_url or video_url,
        instabox=instabox,
    )
    entry["hover"] = hover_url

    lock_path = "media/.gallery.lock"

    def acquire_lock(timeout: float = 240.0) -> None:
        deadline = _time.time() + timeout
        while _time.time() < deadline:
            existing = get(lock_path)
            if existing.status_code == 404:
                try:
                    put(lock_path, json.dumps({"owner": meta["id"], "ts": now_iso()}).encode(), "gallery: lock")
                    return
                except g.GitHubError as e:
                    if e.status in (409, 422):
                        _time.sleep(1)
                        continue
                    raise
            try:
                info = existing.json()
                content = json.loads(base64.b64decode(info["content"]).decode("utf-8"))
                stamp = dt.datetime.fromisoformat(str(content.get("ts")).replace("Z", "+00:00"))
                if (dt.datetime.now(dt.timezone.utc) - stamp).total_seconds() > 120:
                    body = {
                        "message": "gallery: lock",
                        "branch": "gh-pages",
                        "sha": info["sha"],
                        "content": base64.b64encode(json.dumps({"owner": meta["id"], "ts": now_iso()}).encode()).decode(),
                    }
                    try:
                        g._request("PUT", f"/repos/{repo}/contents/{lock_path}", token=token, json_body=body)
                        return
                    except g.GitHubError as e:
                        if e.status in (409, 422):
                            _time.sleep(1)
                            continue
                        raise
            except Exception:  # noqa: BLE001
                pass
            _time.sleep(1)
        raise RuntimeError("could not acquire gallery lock")

    def release_lock() -> None:
        existing = get(lock_path)
        if existing.status_code != 200:
            return
        try:
            info = existing.json()
            content = json.loads(base64.b64decode(info["content"]).decode("utf-8"))
            if content.get("owner") != meta["id"]:
                return
            g._request(
                "DELETE",
                f"/repos/{repo}/contents/{lock_path}",
                token=token,
                json_body={"message": "gallery: unlock", "sha": info["sha"], "branch": "gh-pages"},
            )
        except Exception:  # noqa: BLE001
            pass

    acquire_lock()
    try:
        last_error: Exception | None = None
        for attempt in range(60):
            try:
                legacy_index, _ = get_json("media/index.json")
                manifest, pages_to_upload = ensure_manifest(legacy_index)
                if pages_to_upload:
                    for page in pages_to_upload:
                        put_json(page_path(page["page"]), page, "gallery: migrate page")
                    put_json("media/index.json", manifest, "gallery: migrate index")

                manifest = insert_entry(
                    manifest,
                    entry,
                    lambda path: (get_json(path)[0] or {}),
                    lambda path, value: put_json(path, value, "gallery: page"),
                )
                put_json("media/index.json", manifest, f"gallery: {meta['id']}")
                return {
                    "ok": True,
                    "entry": entry,
                    "count": manifest["stats"]["count"],
                    "page_count": manifest.get("page_count", 1),
                }
            except g.GitHubError as e:
                last_error = e
                if e.status == 409 and attempt < 59:
                    # v9 batch: 100 renders finish in waves and every join+publish
                    # step hits gh-pages at once; tight 5-retry loops starved
                    # under that storm. Bounded exponential backoff rides out the
                    # storm but never burns more than the retry window (v9.5).
                    if not _retry_sleep(attempt, _deadline(150)):
                        raise
                    continue
                raise
        raise RuntimeError(f"could not update gallery index: {last_error}")
    finally:
        release_lock()

