"""Shared configuration, logging and small filesystem helpers."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

import requests

LOG = logging.getLogger("renderkit")

DEFAULT_CACHE = Path(os.environ.get("RENDERKIT_CACHE", "~/.cache/renderkit")).expanduser()
KOKORO_MODEL_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
)
KOKORO_VOICES_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
)
KOKORO_MODEL_SIZE = 320_000_000
KOKORO_VOICES_SIZE = 28_000_000

INSTABOX_KEY_ENV = ("INSTABOX_API_KEY", "INSTABOX_KEY")


def setup_logging(level: str | None = None) -> None:
    """Idempotent logging setup with a compact format for CI logs."""
    if getattr(setup_logging, "_done", False):
        return
    setup_logging._done = True  # type: ignore[attr-defined]
    level_name = (level or os.environ.get("RENDERKIT_LOG", "INFO")).upper()
    logging.basicConfig(
        level=getattr(logging, level_name, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        force=True,
    )


def cache_dir() -> Path:
    p = DEFAULT_CACHE
    p.mkdir(parents=True, exist_ok=True)
    return p


def models_dir() -> Path:
    p = cache_dir() / "models"
    p.mkdir(parents=True, exist_ok=True)
    return p


def env_first(names: Iterable[str], default: str | None = None) -> str | None:
    for n in names:
        v = os.environ.get(n)
        if v:
            return v.strip()
    return default


def slugify(value: str, fallback: str = "scene") -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return s[:60] or fallback


def is_url(value: str) -> bool:
    return bool(urlparse(value).scheme in ("http", "https"))


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


_DOWNLOAD_LOCK = threading.Lock()


def download_file(url: str, dest: Path, expected_min_size: int = 0, timeout: int = 600) -> Path:
    """Stream a file to dest atomically. Skips when a large-enough file exists.

    Serialized process-wide: parallel SFX workers may request the same runtime
    and model at the same time, and a shared .part file would corrupt the
    download or crash the loser on the final rename.
    """
    with _DOWNLOAD_LOCK:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.stat().st_size >= max(1, expected_min_size):
            return dest
        tmp = dest.with_suffix(dest.suffix + ".part")
        LOG.info("downloading %s -> %s", url, dest)
        with requests.get(url, stream=True, timeout=(30, timeout)) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            done = 0
            last_pct = -10
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = int(done * 100 / total)
                        if pct >= last_pct + 10:
                            last_pct = pct
                            LOG.info("  %s%%", pct)
        if tmp.stat().st_size < expected_min_size:
            raise RuntimeError(f"download too small: {tmp} ({tmp.stat().st_size} bytes)")
        os.replace(tmp, dest)
        return dest


def download_to_temp(url: str, suffix: str = "") -> Path:
    fd, name = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    tmp = Path(name)
    with requests.get(url, stream=True, timeout=(30, 600)) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
    return tmp


def human_duration(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 60}:{s % 60:02d}"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def atomic_move(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)


def copy_if_exists(src: Path, dst: Path) -> bool:
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True
