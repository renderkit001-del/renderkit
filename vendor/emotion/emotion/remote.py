"""Keyless model hosting: GitHub release first, HuggingFace fallback.

The model files live on the renderkit repo's own GitHub release
(``model-host-v1``) so CI runners and agents download from GitHub's CDN -
no API key, no HF token, no third-party account. HF mirrors stay as a
fallback for resilience. Everything lands in the caller's model dir and is
never re-downloaded once the files verify.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from urllib.request import Request, urlopen

GH_TAG = "model-host-v1"
GH_REPO = os.environ.get("RK_MODEL_HOST_REPO", "renderkit001-del/renderkit")
HF_REPO = "Cohee/distilbert-base-uncased-go-emotions-onnx"

FILES: dict[str, tuple[int, str]] = {
    # name -> (min bytes, hf path)
    "model_quantized.onnx": (60_000_000, "onnx/model_quantized.onnx"),
    "tokenizer.json": (100_000, "tokenizer.json"),
    "vocab.txt": (100_000, "vocab.txt"),
    "config.json": (500, "config.json"),
}

_UA = "renderkit-model-host/1.0"


def _fetch(url: str, dest: Path, min_size: int, quiet: bool, tries: int = 4) -> Path:
    tmp = dest.with_suffix(dest.suffix + ".part")
    last: Exception | None = None
    for attempt in range(tries):
        try:
            req = Request(url, headers={"User-Agent": _UA})
            with urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
            if tmp.stat().st_size >= min_size:
                os.replace(tmp, dest)
                return dest
            last = RuntimeError(f"{url}: too small ({tmp.stat().st_size}B < {min_size}B)")
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"download failed for {url}: {last}")


def ensure_model(model_dir: Path | str, quiet: bool = True) -> Path:
    """Download/verify the go_emotions ONNX model files. Idempotent."""
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    for name, (min_size, hf_path) in FILES.items():
        dest = model_dir / name
        if dest.exists() and dest.stat().st_size >= min_size:
            continue
        gh_url = f"https://github.com/{GH_REPO}/releases/download/{GH_TAG}/{name}"
        try:
            if not quiet:
                print(f"emotion model: {name} <- github release")
            _fetch(gh_url, dest, min_size, quiet)
            continue
        except Exception as e:  # noqa: BLE001
            if not quiet:
                print(f"emotion model: github missed ({e}); falling back to HF")
        hf_url = f"https://huggingface.co/{HF_REPO}/resolve/main/{hf_path}"
        if not quiet:
            print(f"emotion model: {name} <- huggingface")
        _fetch(hf_url, dest, min_size, quiet)
    return model_dir
