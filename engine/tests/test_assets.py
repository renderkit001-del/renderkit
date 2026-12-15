from __future__ import annotations

import pytest
from PIL import Image

from renderkit.assets import (
    _clamp_size,
    _placeholder,
    _size_attempts,
    generate_image,
    resolve_image_tokens,
)


def test_clamp_size_is_even_and_bounded():
    w, h = _clamp_size(1921, 1081)
    assert (w, h) == (1920, 1080)
    w, h = _clamp_size(127, 3001)
    assert w % 2 == 0 and h % 2 == 0
    assert w >= 128 and h <= 1920


def test_size_attempts_starts_native():
    attempts = _size_attempts(1920, 1080)
    assert attempts[0] == (1920, 1080)
    assert len(attempts) >= 2


def test_placeholder_is_valid_jpeg(tmp_path):
    out = tmp_path / "ph.jpg"
    im = _placeholder("a quiet mountain lake at dawn", 640, 360)
    im.save(out, "JPEG")
    with Image.open(out) as check:
        assert check.size == (640, 360)
    assert out.stat().st_size > 1000


def test_generate_image_without_credentials_uses_placeholder(tmp_path, monkeypatch):
    monkeypatch.setattr("renderkit.assets._cf_creds", lambda: (_ for _ in ()).throw(RuntimeError("no creds")))
    out = tmp_path / "img.jpg"
    res = generate_image("cinematic mountain", 1920, 1080, out, placeholder=True, cache=False)
    assert res.placeholder is True
    assert res.error
    assert out.exists()
    with Image.open(out) as im:
        assert im.size == (1920, 1080)


def test_generate_image_raises_when_placeholder_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr("renderkit.assets._cf_creds", lambda: (_ for _ in ()).throw(RuntimeError("no creds")))
    with pytest.raises(RuntimeError):
        generate_image("x", 512, 512, tmp_path / "x.jpg", placeholder=False, cache=False)


def test_resolve_image_tokens():
    manifest = {"s1": {"bg": {"path": "assets/images/s1__bg.jpg"}}}
    html = '<img src="{{img:bg}}"><img src="{{img:missing}}">'
    out = resolve_image_tokens(html, "s1", manifest)
    assert "assets/images/s1__bg.jpg" in out
    assert "data:image/gif" in out
