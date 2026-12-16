"""Scene image assets: URL/file download plus a deterministic designed fallback.

v6: Cloudflare Workers AI image generation was removed completely. The only
real image sources are ``url`` (direct image URL or local path). An ``ImageRef``
with a ``prompt`` but no ``url`` renders the deterministic designed fallback
(code-only: gradient, soft shapes, beam, grain - no model, no API key, no
network) so a render is never blocked, and the agent is told to either supply
a URL or draw the visual in HTML/CSS/JS.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw

from .config import LOG, cache_dir, is_url
from .spec import ImageRef, Project, Scene


@dataclass
class ImageResult:
    path: Path
    width: int
    height: int
    provider: str
    model: str
    placeholder: bool = False
    error: str = ""


def _designed_fallback(prompt: str, w: int, h: int) -> Image.Image:
    """A deterministic, designed abstract background (gradient, soft shapes, grain).

    Pure code: seeded from the prompt, so the same prompt always yields the
    same image. This is not AI generation - it is a procedural stand-in so a
    missing URL never blocks a render.
    """
    import numpy as np
    from PIL import ImageFilter

    digest = hashlib.sha1((prompt or "renderkit").encode("utf-8")).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:4], "little"))
    palettes = [
        ((7, 18, 26), (18, 92, 112), (242, 184, 96)),
        ((9, 7, 18), (86, 38, 118), (248, 196, 120)),
        ((5, 22, 18), (12, 78, 88), (126, 220, 198)),
        ((18, 9, 10), (116, 38, 58), (240, 150, 82)),
        ((5, 9, 18), (28, 58, 116), (150, 200, 255)),
        ((16, 14, 8), (110, 82, 34), (240, 200, 120)),
    ]
    c1, c2, c3 = (np.array(x, dtype=np.float32) for x in palettes[digest[10] % len(palettes)])

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = (xx / max(1, w)) * 0.55 + (yy / max(1, h)) * 0.45
    img = c1[None, None, :] + (c2 - c1)[None, None, :] * t[:, :, None]

    # soft colour blobs, drawn small and blurred for a smooth studio-light look
    sw, sh = max(32, w // 4), max(32, h // 4)
    mask = Image.new("L", (sw, sh), 0)
    md = ImageDraw.Draw(mask)
    for i in range(4):
        r = int(rng.integers(sw // 5, sw // 2))
        x = int(rng.integers(-r, sw))
        y = int(rng.integers(-r, sh))
        md.ellipse([x - r, y - r, x + r, y + r], fill=int(rng.integers(70, 170)))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(4, sw // 30))).resize((w, h), Image.BILINEAR)
    alpha = np.asarray(mask, dtype=np.float32)[:, :, None] / 255.0 * 0.5
    img = img * (1 - alpha) + c3[None, None, :] * alpha

    # a diagonal light beam
    beam = Image.new("L", (sw, sh), 0)
    bd = ImageDraw.Draw(beam)
    bx = int(rng.integers(sw // 3, 2 * sw // 3))
    bd.polygon([(bx, 0), (bx + sw // 8, 0), (bx - sw // 3, sh), (bx - sw // 2, sh)], fill=110)
    beam = beam.filter(ImageFilter.GaussianBlur(radius=max(3, sw // 40))).resize((w, h), Image.BILINEAR)
    ba = np.asarray(beam, dtype=np.float32)[:, :, None] / 255.0 * 0.28
    img = img * (1 - ba) + 255.0 * ba

    # film grain + vignette
    grain = rng.normal(0, 5.5, (h, w, 1)).astype(np.float32)
    img = img + grain
    cx, cy = w / 2, h / 2
    vign = 1.0 - 0.35 * (((xx - cx) / (w * 0.75)) ** 2 + ((yy - cy) / (h * 0.75)) ** 2)
    img = img * vign[:, :, None]
    img = np.clip(img, 0, 255).astype(np.uint8)
    return Image.fromarray(img, "RGB")


def _save_jpeg(raw: bytes, out_path: Path) -> tuple[int, int]:
    im = Image.open(io.BytesIO(raw))
    im.load()
    im = im.convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, "JPEG", quality=93, optimize=True)
    return im.size


def _save_fallback(prompt: str, w: int, h: int, out_path: Path) -> ImageResult:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im = _designed_fallback(prompt, w, h)
    im.save(out_path, "JPEG", quality=92, optimize=True)
    return ImageResult(out_path, w, h, "fallback", "designed-fallback", placeholder=True)


def resolve_prompt_image(
    prompt: str,
    width: int,
    height: int,
    out_path: Path,
    force: bool = False,
) -> ImageResult:
    """Resolve a prompt-only ImageRef with the deterministic designed fallback.

    There is no AI image generation in v6. The fallback is cached by
    (prompt, size) so re-renders are free.
    """
    key = hashlib.sha1(f"fallback|{prompt}|{width}x{height}".encode("utf-8")).hexdigest()
    cache_path = cache_dir() / "images" / f"{key}.jpg"
    if not force and cache_path.exists() and cache_path.stat().st_size > 1000:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # byte-identical copy: never re-encode on a cache hit
        out_path.write_bytes(cache_path.read_bytes())
        with Image.open(out_path) as im:
            return ImageResult(out_path, im.width, im.height, "fallback", "designed-fallback", placeholder=True)
    LOG.warning(
        "image '%s': no url and no AI image generation in v6; rendering the designed "
        "fallback. Supply a direct image url or draw the visual in HTML/CSS/JS.",
        out_path.name,
    )
    res = _save_fallback(prompt, width, height, out_path)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(out_path.read_bytes())
    return res


def _download_url_image(url: str, out_path: Path, force: bool = False) -> tuple[int, int]:
    key = hashlib.sha1(f"url|{url}".encode("utf-8")).hexdigest()
    cache_path = cache_dir() / "images" / f"{key}.jpg"
    if not force and cache_path.exists() and cache_path.stat().st_size > 1000:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # byte-identical copy: never re-encode on a cache hit
        out_path.write_bytes(cache_path.read_bytes())
        with Image.open(out_path) as im:
            return im.size
    with requests.get(url, stream=True, timeout=(15, 180)) as r:
        r.raise_for_status()
        raw = r.content
    width, height = _save_jpeg(raw, out_path)
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(out_path.read_bytes())
    except OSError as e:  # cache write is best-effort
        LOG.debug("image cache write failed: %s", e)
    return width, height


def collect_images(project: Project) -> list[tuple[Scene, ImageRef]]:
    tasks = []
    for scene in project.scenes:
        for img in scene.images:
            tasks.append((scene, img))
    return tasks


def prepare_images(project: Project, bundle: Path, workers: int | None = None, force: bool = False) -> dict[str, Any]:
    """Resolve every scene image (URL/file download or designed fallback) into the bundle."""
    settings = project.render
    out_dir = bundle / "assets" / "images"
    out_dir.mkdir(parents=True, exist_ok=True)
    tasks = collect_images(project)
    manifest: dict[str, Any] = {}
    if not tasks:
        write_manifest(bundle, manifest)
        return manifest

    workers = workers or settings.image_workers

    def one(scene: Scene, ref: ImageRef) -> tuple[str, str, ImageResult]:
        w = ref.width or project.width
        h = ref.height or project.height
        out = out_dir / f"{scene.id}__{ref.name}.jpg"
        if ref.url:
            if is_url(ref.url):
                width, height = _download_url_image(ref.url, out, force=force)
                res = ImageResult(out, width, height, "url", "url")
            else:
                src = Path(ref.url)
                if not src.exists():
                    raise FileNotFoundError(f"image url path not found: {src}")
                width, height = _save_jpeg(src.read_bytes(), out)
                res = ImageResult(out, width, height, "file", "file")
        else:
            res = resolve_prompt_image(ref.prompt, w, h, out, force=force)
        return scene.id, ref.name, res

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(one, s, i): (s, i) for s, i in tasks}
        for fut in as_completed(futures):
            scene_id, name, res = fut.result()
            manifest.setdefault(scene_id, {})[name] = {
                "path": f"assets/images/{scene_id}__{name}.jpg",
                "width": res.width,
                "height": res.height,
                "provider": res.provider,
                "model": res.model,
                "placeholder": res.placeholder,
                "error": res.error,
            }
    write_manifest(bundle, manifest)
    return manifest


def prepare_assets(project: Project, bundle: Path) -> dict[str, Any]:
    """Copy/download project-level files (fonts, frameworks) into the bundle."""
    out_dir = bundle / "assets" / "files"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {}
    for ref in project.assets:
        dest = out_dir / ref.name
        if is_url(ref.url):
            with requests.get(ref.url, stream=True, timeout=(15, 300)) as r:
                r.raise_for_status()
                with open(dest, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        f.write(chunk)
        else:
            src = Path(ref.url)
            if not src.exists():
                raise FileNotFoundError(f"asset not found: {src}")
            dest.write_bytes(src.read_bytes())
        manifest[ref.name] = {"path": f"assets/files/{ref.name}", "bytes": dest.stat().st_size}
    (bundle / "assets" / "files.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def read_asset_manifest(bundle: Path) -> dict[str, Any]:
    p = bundle / "assets" / "files.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def resolve_asset_tokens(text: str, asset_manifest: dict[str, Any]) -> str:
    def repl(match: "re.Match[str]") -> str:
        name = match.group(1)
        if name in asset_manifest:
            return asset_manifest[name]["path"]
        LOG.warning("unknown asset token '{{asset:%s}}'", name)
        return ""

    return re.sub(r"\{\{asset:([A-Za-z0-9_.-]+)\}\}", repl, text)


def write_manifest(bundle: Path, manifest: dict[str, Any]) -> None:
    (bundle / "assets").mkdir(parents=True, exist_ok=True)
    (bundle / "assets" / "images.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def read_manifest(bundle: Path) -> dict[str, Any]:
    p = bundle / "assets" / "images.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def resolve_image_tokens(text: str, scene_id: str, manifest: dict[str, Any]) -> str:
    """Replace {{img:name}} tokens with bundle-relative asset paths."""
    entries = manifest.get(scene_id, {})

    def repl(match: "re.Match[str]") -> str:
        name = match.group(1)
        if name in entries:
            return entries[name]["path"]
        LOG.warning("unknown image token '{{img:%s}}' in scene %s", name, scene_id)
        return "data:image/gif;base64,R0lGODlhAQABAAAAACw="  # 1x1 transparent

    return re.sub(r"\{\{img:([A-Za-z0-9_-]+)\}\}", repl, text)
