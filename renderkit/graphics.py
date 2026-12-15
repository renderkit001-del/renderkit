"""Social graphics engine: Instagram carousels/posts, YouTube banners/thumbnails, logos.

Every slide is the agent's own HTML/CSS/JS, rendered at the exact platform size
by the same deterministic Chromium stage used for video. Output is PNG/JPEG
(with platform file-size limits), a 60fps preview MP4 and a ZIP for carousels.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from . import assets as assets_mod
from . import browser as browser_mod
from .config import LOG, ensure_dir, now_iso, write_json_atomic
from .spec import (
    GraphicProject,
    Project,
    Scene,
    Voice,
    Captions,
    load_graphic,
)
from .encode import concat_segments, probe_video
from .spec import RenderSettings

PLATFORM_LIMITS = {
    "instagram_carousel": 8_000_000,
    "instagram_single": 8_000_000,
    "youtube_thumbnail": 2_000_000,
    "youtube_banner": 6_000_000,
    "logo": 6_000_000,
}
KIND_LABELS = {
    "instagram_carousel": "Instagram carousel",
    "instagram_single": "Instagram post",
    "youtube_thumbnail": "YouTube thumbnail",
    "youtube_banner": "YouTube banner",
    "logo": "Logo",
}


def _fake_project(gp: GraphicProject) -> Project:
    """A minimal Project wrapper so the stage builder and image pipeline can be reused."""
    return Project.model_validate(
        {
            "id": gp.id,
            "title": gp.title,
            "width": gp.width,
            "height": gp.height,
            "fps": 60,
            "voice": {"provider": "none"},
            "captions": {"enabled": False, "css": ""},
            "scenes": [
                {
                    "id": gp.slides[0].id,
                    "html": gp.slides[0].html,
                    "css": gp.slides[0].css,
                    "js": gp.slides[0].js,
                    "images": [i.model_dump(mode="json") for i in gp.slides[0].images],
                    "background": gp.slides[0].background,
                    "data": gp.slides[0].data,
                    "duration": 1.0,
                }
            ],
            "assets": [a.model_dump(mode="json") for a in gp.assets],
            "data": gp.data,
        }
    )


def _scene_for(gp: GraphicProject, frame) -> tuple[Project, Scene]:
    fake = _fake_project(gp)
    scene = Scene.model_validate(
        {
            "id": frame.id,
            "html": frame.html,
            "css": frame.css,
            "js": frame.js,
            "images": [i.model_dump(mode="json") for i in frame.images],
            "background": frame.background,
            "data": frame.data,
            "duration": 1.0,
        }
    )
    return fake, scene


def prepare_graphic_images(gp: GraphicProject, bundle: Path, workers: int | None = None) -> dict[str, Any]:
    out_dir = bundle / "assets" / "images"
    out_dir.mkdir(parents=True, exist_ok=True)
    tasks: list[tuple[Any, Any]] = []
    for frame in gp.slides:
        for ref in frame.images:
            tasks.append((frame, ref))
    manifest: dict[str, Any] = {}
    if not tasks:
        assets_mod.write_manifest(bundle, {})
        return manifest
    workers = workers or gp.render.image_workers

    def one(frame, ref):
        w = ref.width or int(gp.width)
        h = ref.height or int(gp.height)
        out = out_dir / f"{frame.id}__{ref.name}.jpg"
        if ref.url:
            if assets_mod.is_url(ref.url):
                width, height = assets_mod._download_url_image(ref.url, out)
                res = assets_mod.ImageResult(out, width, height, "url", "url")
            else:
                src = Path(ref.url)
                if not src.exists():
                    raise FileNotFoundError(f"image path not found: {src}")
                width, height = assets_mod._save_jpeg(src.read_bytes(), out)
                res = assets_mod.ImageResult(out, width, height, "file", "file")
        else:
            res = assets_mod.generate_image(
                ref.prompt, w, h, out, placeholder=True,
                model_override=ref.model,
            )
        return frame.id, ref.name, res

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(one, f, r): (f, r) for f, r in tasks}
        for fut in as_completed(futures):
            frame_id, name, res = fut.result()
            manifest.setdefault(frame_id, {})[name] = {
                "path": f"assets/images/{frame_id}__{name}.jpg",
                "width": res.width,
                "height": res.height,
                "provider": res.provider,
                "model": res.model,
                "placeholder": res.placeholder,
                "error": res.error,
            }
    assets_mod.write_manifest(bundle, manifest)
    return manifest


def _save_screenshot(page, path: Path, transparent: bool, max_bytes: int) -> tuple[Path, int]:
    import io

    from PIL import Image

    png = page.screenshot(type="png", omit_background=transparent)
    if len(png) <= max_bytes or transparent:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)
        return path, len(png)
    im = Image.open(io.BytesIO(png)).convert("RGB")
    jpg = path.with_suffix(".jpg")
    im.save(jpg, "JPEG", quality=92, optimize=True)
    return jpg, jpg.stat().st_size


def render_graphic(
    project_source: str | Path | dict,
    out_dir: Path,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    t0 = time.time()
    gp = load_graphic(project_source)
    out_dir = ensure_dir(Path(out_dir))
    bundle = ensure_dir(out_dir / "bundle")
    progress = progress or (lambda d: print(json.dumps(d), flush=True))
    progress({"stage": "graphic", "phase": "start", "id": gp.id, "kind": gp.kind, "slides": len(gp.slides)})

    manifest = prepare_graphic_images(gp, bundle)
    if gp.assets:
        assets_mod.prepare_assets(_fake_project(gp), bundle)
    asset_manifest = assets_mod.read_asset_manifest(bundle)

    slides_dir = ensure_dir(out_dir / "slides")
    server = browser_mod._Server(bundle)
    slides_meta: list[dict[str, Any]] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--force-color-profile=srgb",
                    "--hide-scrollbars",
                    "--disable-lcd-text",
                    "--font-render-hinting=none",
                    "--disable-dev-shm-usage",
                ],
            )
            context = browser.new_context(
                viewport={"width": int(gp.width), "height": int(gp.height)},
                device_scale_factor=1,
            )
            for idx, frame in enumerate(gp.slides):
                proj, scene = _scene_for(gp, frame)
                images = {n: e["path"] for n, e in manifest.get(frame.id, {}).items()}
                timing = {"frames": 60, "duration": 1.0, "start_frame": 0, "voice_offset": 0.0}
                browser_mod.build_stage(proj, scene, timing, manifest, bundle, asset_manifest)
                page = context.new_page()
                page.add_init_script(browser_mod._init_script(proj, scene, timing, images))
                page.goto(f"http://127.0.0.1:{server.port}/stages/{frame.id}/index.html", wait_until="load")
                deadline = time.time() + 60
                while time.time() < deadline:
                    err = page.evaluate("window.__rkError || null")
                    if err:
                        raise RuntimeError(f"graphic slide '{frame.id}' JavaScript error:\n{err}")
                    if page.evaluate("window.__rkReady === true"):
                        break
                    time.sleep(0.15)
                else:
                    raise RuntimeError(f"graphic slide '{frame.id}' never became ready")
                page.evaluate("t => window.__rkSeek(t)", float(frame.capture_time))
                ext = ".png"
                target = slides_dir / f"{idx + 1:02d}-{frame.id}{ext}"
                transparent = bool(gp.transparent) or any(
                    s.background == "transparent" for s in gp.slides
                )
                saved, size = _save_screenshot(
                    page, target, transparent, PLATFORM_LIMITS.get(gp.kind, 8_000_000)
                )
                page.close()
                slides_meta.append(
                    {
                        "id": frame.id,
                        "file": saved.name,
                        "path": str(saved),
                        "bytes": size,
                        "width": int(gp.width),
                        "height": int(gp.height),
                    }
                )
                LOG.info("graphic slide %s -> %s (%.2f MB)", frame.id, saved.name, size / 1e6)
                progress({"stage": "graphic", "phase": "slide", "slide": frame.id, "file": saved.name})
            context.close()
            browser.close()
    finally:
        server.close()

    # 60fps preview: 2 seconds per slide, capped at 1280px wide.
    clips: list[Path] = []
    clip_dir = ensure_dir(out_dir / "preview-clips")
    for i, slide in enumerate(slides_meta):
        src = Path(slide["path"])
        clip = clip_dir / f"clip-{i:03d}.mp4"
        cmd = [
            "ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(src), "-t", "2",
            "-r", "60", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p",
        ]
        if int(gp.width) > 1280:
            cmd += ["-vf", "scale=1280:-2"]
        cmd.append(str(clip))
        subprocess.run(cmd, check=True, capture_output=True)
        clips.append(clip)
    preview = out_dir / "preview.mp4"
    concat_segments(clips, preview, 60, RenderSettings(encoder_preset="veryfast", crf=22))
    probe = probe_video(preview)
    for clip in clips:
        clip.unlink(missing_ok=True)
    import shutil as _shutil

    _shutil.rmtree(clip_dir, ignore_errors=True)
    (out_dir / "preview.txt").unlink(missing_ok=True)

    zip_path: Path | None = None
    if gp.kind == "instagram_carousel":
        import zipfile

        zip_path = out_dir / "carousel.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for slide in slides_meta:
                z.write(slide["path"], arcname=slide["file"])

    total_bytes = sum(s["bytes"] for s in slides_meta)
    meta = {
        "id": gp.id,
        "title": gp.title,
        "description": gp.description,
        "tags": gp.tags,
        "kind": gp.kind,
        "kind_label": KIND_LABELS.get(gp.kind, gp.kind),
        "width": int(gp.width),
        "height": int(gp.height),
        "orientation": gp.orientation,
        "transparent": bool(gp.transparent),
        "slides": slides_meta,
        "slide_count": len(slides_meta),
        "preview": "preview.mp4",
        "preview_duration": probe.get("duration"),
        "zip": zip_path.name if zip_path else None,
        "bytes": total_bytes,
        "created_at": now_iso(),
        "render_ms": int((time.time() - t0) * 1000),
    }
    write_json_atomic(out_dir / "graphic.json", meta)
    progress({"stage": "graphic", "phase": "done", "slides": len(slides_meta), "ms": meta["render_ms"]})
    return meta


def publish_graphic_to_github(
    repo: str,
    token: str,
    meta: dict[str, Any],
    media_dir: Path,
    release_url: str = "",
    instabox: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Publish a graphic pack to media/graphics/<id>/ and merge media/graphics.json."""
    import base64

    from . import github as g

    media_dir = Path(media_dir)
    g.ensure_branch(repo, "gh-pages", token)

    def get(path: str):
        return g._request("GET", f"/repos/{repo}/contents/{path}?ref=gh-pages", token=token, ok_statuses=(200, 404))

    def put(path: str, data: bytes, message: str) -> None:
        body: dict[str, Any] = {"message": message, "content": base64.b64encode(data).decode(), "branch": "gh-pages"}
        for attempt in range(6):
            existing = get(path)
            if existing.status_code == 200:
                body["sha"] = existing.json()["sha"]
            try:
                g._request("PUT", f"/repos/{repo}/contents/{path}", token=token, json_body=body)
                return
            except g.GitHubError as e:
                if e.status == 409 and attempt < 5:
                    continue
                raise

    prefix = f"media/graphics/{meta['id']}"
    slide_entries: list[dict[str, Any]] = []
    for slide in meta.get("slides", []):
        src = media_dir / "slides" / slide["file"]
        if not src.exists():
            continue
        put(f"{prefix}/{slide['file']}", src.read_bytes(), f"graphic: {meta['id']} {slide['file']}")
        slide_entries.append(
            {
                "id": slide["id"],
                "file": slide["file"],
                "url": f"{prefix}/{slide['file']}",
                "bytes": slide["bytes"],
                "width": slide["width"],
                "height": slide["height"],
            }
        )
    for name in ("preview.mp4", "graphic.json"):
        src = media_dir / name
        if src.exists():
            put(f"{prefix}/{name}", src.read_bytes(), f"graphic: {meta['id']} {name}")
    if meta.get("zip"):
        src = media_dir / meta["zip"]
        if src.exists():
            put(f"{prefix}/{meta['zip']}", src.read_bytes(), f"graphic: {meta['id']} zip")

    entry = {
        "id": meta["id"],
        "title": meta["title"],
        "description": meta.get("description", ""),
        "tags": meta.get("tags", []),
        "kind": meta["kind"],
        "kind_label": meta.get("kind_label", KIND_LABELS.get(meta["kind"], meta["kind"])),
        "width": meta["width"],
        "height": meta["height"],
        "orientation": meta.get("orientation", "horizontal"),
        "slides": slide_entries,
        "slide_count": len(slide_entries),
        "preview": f"{prefix}/preview.mp4",
        "zip": f"{prefix}/{meta['zip']}" if meta.get("zip") else None,
        "download_url": release_url or (slide_entries[0]["url"] if slide_entries else ""),
        "bytes": meta.get("bytes", 0),
        "created_at": meta.get("created_at") or now_iso(),
        "render_ms": meta.get("render_ms", 0),
        "instabox": instabox,
    }
    last_error: Exception | None = None
    for attempt in range(6):
        existing = get("media/graphics.json")
        if existing.status_code == 200:
            info = existing.json()
            index = json.loads(base64.b64decode(info["content"]).decode("utf-8"))
            sha = info["sha"]
        else:
            index = {"graphics": [], "stats": {"count": 0}}
            sha = None
        index["graphics"] = [x for x in index.get("graphics", []) if x.get("id") != entry["id"]]
        index["graphics"].append(entry)
        index["graphics"] = sorted(index["graphics"], key=lambda x: x.get("created_at", ""), reverse=True)
        index["stats"] = {
            "count": len(index["graphics"]),
            "carousels": sum(1 for x in index["graphics"] if x.get("kind") == "instagram_carousel"),
            "thumbnails": sum(1 for x in index["graphics"] if x.get("kind") == "youtube_thumbnail"),
            "banners": sum(1 for x in index["graphics"] if x.get("kind") == "youtube_banner"),
            "logos": sum(1 for x in index["graphics"] if x.get("kind") == "logo"),
        }
        index["updated_at"] = now_iso()
        body: dict[str, Any] = {
            "message": f"graphic: {meta['id']}",
            "content": base64.b64encode(json.dumps(index, ensure_ascii=False, indent=2).encode()).decode(),
            "branch": "gh-pages",
        }
        if sha:
            body["sha"] = sha
        try:
            g._request("PUT", f"/repos/{repo}/contents/media/graphics.json", token=token, json_body=body)
            return {"ok": True, "entry": entry, "count": len(index["graphics"])}
        except g.GitHubError as e:
            last_error = e
            if e.status == 409 and attempt < 5:
                continue
            raise
    raise RuntimeError(f"could not update graphics index: {last_error}")
