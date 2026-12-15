"""Cloudflare Workers AI image generation for scene images.

Provider order is automatic and every provider is tried in turn, so a single
model outage never blocks a render. Lucid Origin is the default because it is
fast, sharp and accepts arbitrary aspect ratios (including 1080x1920 vertical
and 1920x1080 horizontal at full resolution).

All images are cached by (provider, model, prompt, size) so re-renders are
cheap and a video can be regenerated without spending neurons again.
"""
from __future__ import annotations

import base64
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

from .config import CF_ACCOUNT_ENV, CF_TOKEN_ENV, LOG, cache_dir, env_first, is_url
from .spec import ImageRef, Project, Scene

CF_BASE = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"

PROVIDERS: dict[str, dict[str, str]] = {
    "lucid": {"model": "@cf/leonardo/lucid-origin", "mode": "json"},
    "klein": {"model": "@cf/black-forest-labs/flux-2-klein-4b", "mode": "multipart"},
    "phoenix": {"model": "@cf/leonardo/phoenix-1.0", "mode": "json"},
    "schnell": {"model": "@cf/black-forest-labs/flux-1-schnell", "mode": "json", "square_only": "1"},
}
MODEL_TO_PROVIDER = {v["model"]: k for k, v in PROVIDERS.items()}
DEFAULT_ORDER = ["lucid", "klein", "phoenix", "schnell"]
MAX_SIDE = 1920
MIN_SIDE = 128


@dataclass
class ImageResult:
    path: Path
    width: int
    height: int
    provider: str
    model: str
    placeholder: bool = False
    error: str = ""


def _cf_creds() -> tuple[str, str]:
    token = env_first(CF_TOKEN_ENV)
    account = env_first(CF_ACCOUNT_ENV)
    if not token or not account:
        raise RuntimeError(
            "Cloudflare credentials missing: set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID "
            "(or CF_API_TOKEN / CF_ACCOUNT_ID)"
        )
    return token, account


def _clamp_size(w: int, h: int) -> tuple[int, int]:
    w = max(MIN_SIDE, min(MAX_SIDE, int(w)))
    h = max(MIN_SIDE, min(MAX_SIDE, int(h)))
    return w - (w % 2), h - (h % 2)


def _size_attempts(w: int, h: int) -> list[tuple[int, int]]:
    """Request native size first, then progressively smaller safe sizes."""
    out: list[tuple[int, int]] = []
    for limit in (1920, 1280, 1024, 768):
        scale = min(1.0, limit / max(w, h))
        sw, sh = _clamp_size(int(round(w * scale)), int(round(h * scale)))
        if (sw, sh) not in out:
            out.append((sw, sh))
        if max(sw, sh) <= 768:
            break
    return out


def _request_json_model(token: str, account: str, model: str, prompt: str, w: int, h: int, timeout: int) -> bytes:
    url = CF_BASE.format(account=account, model=model)
    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"prompt": prompt, "width": w, "height": h},
        timeout=(15, timeout),
    )
    if r.status_code >= 400:
        raise RuntimeError(f"{model} HTTP {r.status_code}: {r.text[:300]}")
    ctype = r.headers.get("content-type", "")
    if "json" in ctype:
        data = r.json()
        if not data.get("success", True):
            raise RuntimeError(f"{model} API error: {json.dumps(data)[:300]}")
        img = (data.get("result") or {}).get("image")
        if not img:
            raise RuntimeError(f"{model} returned no image")
        return base64.b64decode(img)
    if len(r.content) > 1000:
        return r.content
    raise RuntimeError(f"{model} returned unexpected content-type {ctype}")


def _request_multipart_model(token: str, account: str, model: str, prompt: str, w: int, h: int, timeout: int) -> bytes:
    url = CF_BASE.format(account=account, model=model)
    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "prompt": (None, prompt),
            "width": (None, str(w)),
            "height": (None, str(h)),
        },
        timeout=(15, timeout),
    )
    if r.status_code >= 400:
        raise RuntimeError(f"{model} HTTP {r.status_code}: {r.text[:300]}")
    data = r.json()
    if not data.get("success", True):
        raise RuntimeError(f"{model} API error: {json.dumps(data)[:300]}")
    img = (data.get("result") or {}).get("image")
    if not img:
        raise RuntimeError(f"{model} returned no image")
    return base64.b64decode(img)


def _fetch_provider(
    provider: str,
    token: str,
    account: str,
    prompt: str,
    w: int,
    h: int,
    timeout: int,
) -> tuple[bytes, str, int, int]:
    cfg = PROVIDERS[provider]
    model = cfg["model"]
    last_error: Exception | None = None
    for aw, ah in _size_attempts(w, h):
        if cfg.get("square_only") and aw != ah:
            raise RuntimeError("square-only provider")
        try:
            if cfg["mode"] == "multipart":
                raw = _request_multipart_model(token, account, model, prompt, aw, ah, timeout)
            else:
                raw = _request_json_model(token, account, model, prompt, aw, ah, timeout)
            return raw, model, aw, ah
        except Exception as e:  # noqa: BLE001 - try the next size
            last_error = e
            msg = str(e).lower()
            if "width" in msg or "height" in msg or "size" in msg or " 400" in msg:
                continue
            raise
    raise RuntimeError(f"all sizes failed for {model}: {last_error}")


def _placeholder(prompt: str, w: int, h: int) -> Image.Image:
    digest = hashlib.sha1((prompt or "renderkit").encode("utf-8")).digest()
    c1 = tuple(18 + b % 55 for b in digest[:3])
    c2 = tuple(85 + b % 95 for b in digest[3:6])
    img = Image.new("RGB", (w, h), c1)
    draw = ImageDraw.Draw(img)
    steps = 64
    for i in range(steps):
        t = i / (steps - 1)
        col = tuple(int(c1[j] + (c2[j] - c1[j]) * t) for j in range(3))
        y = int(h * i / steps)
        draw.rectangle([0, y, w, y + h // steps + 1], fill=col)
    vign = Image.new("L", (w, h), 0)
    vd = ImageDraw.Draw(vign)
    for i in range(60):
        a = int(110 * (1 - i / 60))
        vd.rectangle([i * w // 120, i * h // 120, w - i * w // 120, h - i * h // 120], outline=a)
    black = Image.new("RGB", (w, h), (0, 0, 0))
    img = Image.composite(black, img, vign.point(lambda v: int(v * 0.6)))
    return img


def _save_jpeg(raw: bytes, out_path: Path) -> tuple[int, int]:
    im = Image.open(io.BytesIO(raw))
    im.load()
    im = im.convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, "JPEG", quality=93, optimize=True)
    return im.size


def generate_image(
    prompt: str,
    width: int,
    height: int,
    out_path: Path,
    providers: list[str] | None = None,
    model_override: str = "",
    timeout: int = 300,
    placeholder: bool = True,
    cache: bool = True,
) -> ImageResult:
    """Generate one image, trying providers/sizes until one succeeds."""
    provider_list = [p for p in (providers or DEFAULT_ORDER) if p in PROVIDERS]
    custom_model = ""
    if model_override and model_override != "auto":
        if model_override in PROVIDERS:
            provider_list = [model_override]
        elif model_override in MODEL_TO_PROVIDER:
            provider_list = [MODEL_TO_PROVIDER[model_override]]
        else:
            custom_model = model_override
            provider_list = []

    w, h = _clamp_size(width, height)
    key_src = "|".join(
        [model_override or "auto", ",".join(provider_list) or custom_model, prompt, str(w), str(h)]
    )
    key = hashlib.sha1(key_src.encode("utf-8")).hexdigest()
    cache_path = cache_dir() / "images" / f"{key}.jpg"
    if cache and cache_path.exists() and cache_path.stat().st_size > 1000:
        _save_jpeg(cache_path.read_bytes(), out_path)
        with Image.open(out_path) as im:
            return ImageResult(out_path, im.width, im.height, "cache", "cache")

    errors: list[str] = []
    try:
        token, account = _cf_creds()
    except Exception as e:  # noqa: BLE001
        errors.append(str(e))
        token = account = ""

    if token:
        attempts: list[tuple[str, str]] = []
        if custom_model:
            attempts.append(("custom", custom_model))
        for provider in provider_list:
            attempts.append((provider, PROVIDERS[provider]["model"]))
        for provider, model in attempts:
            try:
                if custom_model:
                    try:
                        raw = _request_json_model(token, account, model, prompt, w, h, timeout)
                        aw, ah = w, h
                    except Exception:
                        raw = _request_multipart_model(token, account, model, prompt, w, h, timeout)
                        aw, ah = w, h
                else:
                    raw, model, aw, ah = _fetch_provider(provider, token, account, prompt, w, h, timeout)
                _save_jpeg(raw, out_path)
                if cache:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_bytes(out_path.read_bytes())
                LOG.info("image ok: %s via %s (%sx%s)", out_path.name, model, aw, ah)
                return ImageResult(out_path, aw, ah, provider, model)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{provider or model}: {e}")
                LOG.warning("image provider %s failed: %s", provider or model, e)

    if not placeholder:
        raise RuntimeError("image generation failed: " + " | ".join(errors))
    LOG.error("image generation failed, using placeholder: %s", errors[-1] if errors else "unknown")
    im = _placeholder(prompt, w, h)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, "JPEG", quality=92, optimize=True)
    return ImageResult(
        out_path, w, h, "placeholder", "placeholder", placeholder=True, error=errors[-1] if errors else ""
    )


def _download_url_image(url: str, out_path: Path) -> tuple[int, int]:
    with requests.get(url, stream=True, timeout=(15, 180)) as r:
        r.raise_for_status()
        raw = r.content
    return _save_jpeg(raw, out_path)


def collect_images(project: Project) -> list[tuple[Scene, ImageRef]]:
    tasks = []
    for scene in project.scenes:
        for img in scene.images:
            tasks.append((scene, img))
    return tasks


def prepare_images(project: Project, bundle: Path, workers: int | None = None) -> dict[str, Any]:
    """Generate/download every scene image into the bundle, in parallel."""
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
                width, height = _download_url_image(ref.url, out)
                res = ImageResult(out, width, height, "url", "url")
            else:
                src = Path(ref.url)
                if not src.exists():
                    raise FileNotFoundError(f"image url path not found: {src}")
                width, height = _save_jpeg(src.read_bytes(), out)
                res = ImageResult(out, width, height, "file", "file")
        else:
            res = generate_image(
                ref.prompt,
                w,
                h,
                out,
                providers=settings.image_providers,
                model_override=ref.model or (settings.image_model if settings.image_model != "auto" else ""),
                placeholder=settings.placeholder_on_image_error,
            )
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
