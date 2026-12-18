"""Keyless BGM model hosting: GitHub release first, HuggingFace fallback.

The SkyTNT midi-model weights (tv2o-medium ONNX pair) + a GM soundfont ship
on the renderkit repo's own GitHub release (``model-host-v1``) - GitHub CDN
in CI, no key, no token. HF mirrors remain as fallback.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from urllib.request import Request, urlopen

GH_TAG = "model-host-v1"
GH_REPO = os.environ.get("RK_MODEL_HOST_REPO", "renderkit001-del/renderkit")
HF_MIDI = "skytnt/midi-model-tv2o-medium"
HF_SF = "skytnt/midi-model"

FILES: dict[str, tuple[int, str, str]] = {
    # name -> (min bytes, hf repo, hf path)
    "model_base.onnx": (800_000_000, HF_MIDI, "onnx/model_base.onnx"),
    "model_token.onnx": (110_000_000, HF_MIDI, "onnx/model_token.onnx"),
    "config.json": (1_000, HF_MIDI, "config.json"),
}
SOUNDFONT = ("soundfont.sf2", 50_000_000, HF_SF, "soundfont.sf2")

_UA = "renderkit-model-host/1.0"


def _fetch(url: str, dest: Path, min_size: int, tries: int = 4) -> Path:
    tmp = dest.with_suffix(dest.suffix + ".part")
    last: Exception | None = None
    for attempt in range(tries):
        try:
            req = Request(url, headers={"User-Agent": _UA})
            with urlopen(req, timeout=600) as r, open(tmp, "wb") as f:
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


def _get(model_dir: Path, name: str, min_size: int, hf_repo: str, hf_path: str, quiet: bool) -> Path:
    dest = model_dir / name
    if dest.exists() and dest.stat().st_size >= min_size:
        return dest
    try:
        if not quiet:
            print(f"bgm model: {name} <- github release")
        return _fetch(f"https://github.com/{GH_REPO}/releases/download/{GH_TAG}/{name}", dest, min_size)
    except Exception as e:  # noqa: BLE001
        if not quiet:
            print(f"bgm model: github missed ({e}); falling back to HF")
    if not quiet:
        print(f"bgm model: {name} <- huggingface")
    return _fetch(f"https://huggingface.co/{hf_repo}/resolve/main/{hf_path}", dest, min_size)


def ensure_model(
    model_dir: Path | str,
    include_soundfont: bool = False,
    quiet: bool = True,
) -> Path:
    """Download/verify the midi-model ONNX pair (+ optional soundfont)."""
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    for name, (min_size, hf_repo, hf_path) in FILES.items():
        _get(model_dir, name, min_size, hf_repo, hf_path, quiet)
    if include_soundfont:
        name, min_size, hf_repo, hf_path = SOUNDFONT
        _get(model_dir, name, min_size, hf_repo, hf_path, quiet)
    return model_dir


def soundfont_path(model_dir: Path | str) -> Path | None:
    p = Path(model_dir) / SOUNDFONT[0]
    return p if p.exists() and p.stat().st_size >= SOUNDFONT[1] else None
