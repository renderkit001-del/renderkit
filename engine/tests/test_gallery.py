from __future__ import annotations

import json

import pytest

from renderkit.gallery import add_video, index_path, init_pages, load_index, stats


def make_gallery_src(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "index.html").write_text("<html>gallery</html>")
    (src / "style.css").write_text("body{}")
    (src / "app.js").write_text("console.log(1)")
    return src


def meta(video_id="clip-1"):
    return {
        "id": video_id,
        "title": "Clip",
        "description": "d",
        "tags": ["a"],
        "orientation": "vertical",
        "width": 1080,
        "height": 1920,
        "fps": 60,
        "duration": 12.5,
        "created_at": "2026-01-01T00:00:00Z",
        "scene_count": 3,
    }


def test_init_pages_copies_assets_and_creates_index(tmp_path):
    pages = tmp_path / "pages"
    init_pages(pages, make_gallery_src(tmp_path))
    assert (pages / "index.html").exists()
    assert (pages / "media").is_dir()
    assert (pages / "media" / "index.json").exists()
    assert load_index(pages)["videos"] == []


def test_add_video_copies_files_and_merges_entry(tmp_path):
    pages = tmp_path / "pages"
    init_pages(pages, make_gallery_src(tmp_path))
    video = tmp_path / "video.mp4"
    video.write_bytes(b"\x00" * 5000)
    poster = tmp_path / "poster.jpg"
    poster.write_bytes(b"\xff\xd8" + b"0" * 500)
    vtt = tmp_path / "captions.vtt"
    vtt.write_text("WEBVTT\n")
    srt = tmp_path / "captions.srt"
    srt.write_text("1\n")
    entry = add_video(pages, meta(), video, poster, vtt, srt, release_url="https://x/video.mp4")
    assert entry["video_url"] == "media/clip-1/video.mp4"
    assert (pages / "media" / "clip-1" / "video.mp4").exists()
    idx = load_index(pages)
    assert len(idx["videos"]) == 1
    assert idx["videos"][0]["id"] == "clip-1"
    assert stats(idx)["count"] == 1


def test_add_video_replaces_same_id(tmp_path):
    pages = tmp_path / "pages"
    init_pages(pages, make_gallery_src(tmp_path))
    video = tmp_path / "video.mp4"
    video.write_bytes(b"\x00" * 1000)
    add_video(pages, meta("same"), video, None, None, None)
    add_video(pages, {**meta("same"), "title": "Updated"}, video, None, None, None)
    assert len(load_index(pages)["videos"]) == 1
    assert load_index(pages)["videos"][0]["title"] == "Updated"


def test_oversized_video_uses_release_url(tmp_path):
    pages = tmp_path / "pages"
    init_pages(pages, make_gallery_src(tmp_path))
    video = tmp_path / "video.mp4"
    video.write_bytes(b"\x00" * 2000)
    entry = add_video(pages, meta(), video, None, None, None, release_url="https://release", max_video_mb=0.001)
    assert entry["video_url"] == "https://release"
    assert not (pages / "media" / "clip-1" / "video.mp4").exists()
