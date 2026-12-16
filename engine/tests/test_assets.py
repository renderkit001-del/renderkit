"""v6 asset pipeline tests: URL/file images, designed fallback, no AI generation."""
from __future__ import annotations

import json

import pytest
from PIL import Image

from renderkit.assets import (
    _designed_fallback,
    prepare_images,
    resolve_prompt_image,
    resolve_image_tokens,
    write_manifest,
)
from renderkit.spec import Project


def test_designed_fallback_is_deterministic_and_valid(tmp_path):
    a = _designed_fallback("a quiet mountain lake at dawn", 640, 360)
    b = _designed_fallback("a quiet mountain lake at dawn", 640, 360)
    import numpy as np

    assert a.size == (640, 360)
    assert np.array_equal(np.asarray(a), np.asarray(b)), "same prompt must give the same image"
    out = tmp_path / "ph.jpg"
    a.save(out, "JPEG")
    assert out.stat().st_size > 1000


def test_resolve_prompt_image_uses_fallback_and_caches(tmp_path, monkeypatch):
    monkeypatch.setenv("RENDERKIT_CACHE", str(tmp_path / "cache"))
    out = tmp_path / "img.jpg"
    res = resolve_prompt_image("cinematic mountain", 640, 360, out)
    assert res.placeholder is True
    assert res.provider == "fallback"
    assert out.exists()
    with Image.open(out) as im:
        assert im.size == (640, 360)
    # second call hits the cache and yields the same bytes
    out2 = tmp_path / "img2.jpg"
    res2 = resolve_prompt_image("cinematic mountain", 640, 360, out2)
    assert res2.provider == "fallback"
    assert out.read_bytes() == out2.read_bytes()


def test_prepare_images_prompt_only_never_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv("RENDERKIT_CACHE", str(tmp_path / "cache"))
    local = tmp_path / "logo.png"
    from PIL import Image

    Image.new("RGB", (64, 64), (200, 60, 30)).save(local)
    project = Project.model_validate(
        {
            "id": "imgtest",
            "title": "Image test",
            "width": 320,
            "height": 256,
            "voice": {"provider": "none"},
            "scenes": [
                {
                    "id": "s1",
                    "duration": 1.0,
                    "images": [
                        {"name": "bg", "prompt": "soft studio gradient"},
                        {"name": "logo", "url": str(local)},
                    ],
                }
            ],
        }
    )
    manifest = prepare_images(project, tmp_path / "bundle", workers=2)
    entry = manifest["s1"]["bg"]
    assert entry["provider"] == "fallback"
    assert entry["placeholder"] is True
    assert (tmp_path / "bundle" / "assets" / "images" / "s1__bg.jpg").exists()
    assert manifest["s1"]["logo"]["provider"] == "file"
    assert manifest["s1"]["logo"]["width"] == 64


def test_resolve_image_tokens():
    manifest = {"s1": {"bg": {"path": "assets/images/s1__bg.jpg"}}}
    html = '<img src="{{img:bg}}"><img src="{{img:missing}}">'
    out = resolve_image_tokens(html, "s1", manifest)
    assert "assets/images/s1__bg.jpg" in out
    assert "data:image/gif" in out


def test_imageref_still_accepts_url_images():
    from renderkit.spec import Project

    p = Project.model_validate(
        {
            "id": "urlimg",
            "title": "Url image",
            "scenes": [
                {
                    "id": "s1",
                    "duration": 1.0,
                    "images": [{"name": "pic", "url": "https://example.com/pic.jpg"}],
                }
            ],
        }
    )
    assert p.scenes[0].images[0].url == "https://example.com/pic.jpg"
