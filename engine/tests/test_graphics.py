from __future__ import annotations

import pytest
from pydantic import ValidationError

from renderkit.spec import GraphicProject, load_graphic


def base(kind="instagram_single", **kw):
    data = {
        "id": "graphic-1",
        "title": "Graphic",
        "kind": kind,
        "slides": [{"id": "one", "html": "<h1>Hi</h1>"}],
    }
    data.update(kw)
    return GraphicProject.model_validate(data)


def test_platform_defaults():
    assert (base("instagram_single").width, base("instagram_single").height) == (1080, 1350)
    assert (base("youtube_thumbnail").width, base("youtube_thumbnail").height) == (1280, 720)
    assert (base("youtube_banner").width, base("youtube_banner").height) == (2560, 1440)
    logo = base("logo")
    assert (logo.width, logo.height, logo.transparent) == (1080, 1080, True)


def test_carousel_limit():
    with pytest.raises(ValidationError):
        base("instagram_carousel", slides=[{"id": f"s{i}", "html": "x"} for i in range(21)])


def test_single_limit():
    with pytest.raises(ValidationError):
        base("youtube_thumbnail", slides=[{"id": "a", "html": "x"}, {"id": "b", "html": "y"}])


def test_load_graphic_json_string():
    g = load_graphic(base().model_dump_json())
    assert g.id == "graphic-1"


def test_render_graphic_thumbnail(tmp_path):
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            b.close()
    except Exception:  # noqa: BLE001
        pytest.skip("chromium not installed")
    from renderkit.graphics import render_graphic

    gp = GraphicProject.model_validate(
        {
            "id": "thumb-test",
            "title": "Thumb",
            "kind": "youtube_thumbnail",
            "slides": [
                {
                    "id": "one",
                    "html": "<div class='x'>HELLO</div>",
                    "css": ".x{position:absolute;inset:0;display:grid;place-items:center;background:#05070c;color:#fff;font:800 90px system-ui}",
                }
            ],
        }
    )
    out = tmp_path / "out"
    meta = render_graphic(gp, out)
    assert meta["slide_count"] == 1
    assert meta["width"] == 1280 and meta["height"] == 720
    assert (out / "slides" / "01-one.png").exists()
    assert (out / "preview.mp4").exists()
    assert meta["preview_duration"] == pytest.approx(2.0, abs=0.1)
