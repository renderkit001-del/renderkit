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

# YouTube banner: the strip every device actually shows. Content outside this
# rectangle is cut on desktop and mobile, so the engine also exports a cropped
# "safe" preview (what YouTube will display) plus a guides version.
YT_BANNER_SAFE = (1546, 423)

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
            res = assets_mod.resolve_prompt_image(ref.prompt, w, h, out)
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


def _banner_safe_crop(src: Path, out: Path) -> tuple[int, int]:
    """Crop the YouTube banner to the 1546x423 safe strip every device shows."""
    from PIL import Image

    with Image.open(src) as im:
        w, h = im.size
        sw, sh = YT_BANNER_SAFE
        x0, y0 = (w - sw) // 2, (h - sh) // 2
        crop = im.crop((x0, y0, x0 + sw, y0 + sh))
        crop.save(out, "PNG", optimize=True)
    return YT_BANNER_SAFE


def _banner_guides(src: Path, out: Path) -> tuple[int, int]:
    """Overlay the safe-area rectangle (and the desktop crop) for authoring."""
    from PIL import Image, ImageDraw

    with Image.open(src) as im:
        rgba = im.convert("RGB").copy()
        w, h = rgba.size
        sw, sh = YT_BANNER_SAFE
        x0, y0 = (w - sw) // 2, (h - sh) // 2
        draw = ImageDraw.Draw(rgba)
        # safe area (solid corners)
        draw.rectangle([x0, y0, x0 + sw, y0 + sh], outline=(103, 232, 249), width=4)
        # desktop shows the full 2560 width but only the middle 423px strip
        draw.rectangle([0, y0, w, y0 + sh], outline=(251, 191, 36), width=2)
        # mobile shows roughly the middle 1546x423 too; tint the cut zones
        overlay = Image.new("RGB", rgba.size, (0, 0, 0))
        mask = Image.new("L", rgba.size, 0)
        m = ImageDraw.Draw(mask)
        m.rectangle([x0, y0, x0 + sw, y0 + sh], fill=255)
        mask = mask.point(lambda v: 255 - v)  # invert: tint outside the safe area
        dimmed = Image.blend(rgba, overlay, 0.45)
        rgba = Image.composite(dimmed, rgba, mask)
        draw = ImageDraw.Draw(rgba)
        draw.rectangle([x0, y0, x0 + sw, y0 + sh], outline=(103, 232, 249), width=4)
        draw.rectangle([0, y0, w, y0 + sh], outline=(251, 191, 36), width=2)
        rgba.save(out, "PNG", optimize=True)
    return rgba.size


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
                # v8.1: graphic flag - social images are captured, not played:
                # no life floor, the frame is exactly what the agent authored.
                timing = {"frames": 60, "duration": 1.0, "start_frame": 0, "voice_offset": 0.0, "graphic": True}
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
                transparent = bool(gp.transparent) or frame.background == "transparent"
                saved, size = _save_screenshot(
                    page, target, transparent, PLATFORM_LIMITS.get(gp.kind, 8_000_000)
                )
                page.close()
                slide_entry = {
                    "id": frame.id,
                    "file": saved.name,
                    "path": str(saved),
                    "bytes": size,
                    "width": int(gp.width),
                    "height": int(gp.height),
                }
                if gp.kind == "youtube_banner" and not transparent:
                    # What YouTube actually shows on desktop/mobile plus a
                    # guides version, so nothing important gets cut off again.
                    safe_path = slides_dir / f"{idx + 1:02d}-{frame.id}-safe.png"
                    guides_path = slides_dir / f"{idx + 1:02d}-{frame.id}-guides.png"
                    sw, sh = _banner_safe_crop(saved, safe_path)
                    gw, gh = _banner_guides(saved, guides_path)
                    slide_entry["safe_file"] = safe_path.name
                    slide_entry["guides_file"] = guides_path.name
                    slide_entry["safe_size"] = [sw, sh]
                    LOG.info(
                        "banner safe area %sx%s exported for %s (safe + guides)",
                        sw, sh, frame.id,
                    )
                slides_meta.append(slide_entry)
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
        entry_out: dict[str, Any] = {
            "id": slide["id"],
            "file": slide["file"],
            "url": f"{prefix}/{slide['file']}",
            "bytes": slide["bytes"],
            "width": slide["width"],
            "height": slide["height"],
        }
        for extra_key in ("safe_file", "guides_file"):
            if slide.get(extra_key):
                extra_src = media_dir / "slides" / slide[extra_key]
                if extra_src.exists():
                    put(f"{prefix}/{slide[extra_key]}", extra_src.read_bytes(), f"graphic: {meta['id']} {slide[extra_key]}")
                    entry_out[extra_key] = slide[extra_key]
                    entry_out[extra_key.replace("_file", "_url")] = f"{prefix}/{slide[extra_key]}"
        slide_entries.append(entry_out)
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
