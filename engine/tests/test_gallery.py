from __future__ import annotations

import json

import pytest

from renderkit import github as gh
from renderkit.gallery import (
    MAX_EMBED_MB,
    add_video,
    index_path,
    init_pages,
    load_index,
    publish_entry_to_github,
    stats,
)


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


class FakeResponse:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data


class FakeGitHub:
    """Stands in for the Contents API: keeps file bytes, records writes, can reject blobs."""

    def __init__(self, reject=None):
        self.files: dict[str, bytes] = {}
        self.reject = reject or []
        self.puts: list[str] = []

    def request(self, method, path, **kwargs):
        import base64

        clean = path.split("?")[0].removeprefix("/repos/o/r/contents/")
        if method == "GET":
            if clean not in self.files:
                return FakeResponse(404, {"message": "Not Found"})
            return FakeResponse(
                200,
                {"content": base64.b64encode(self.files[clean]).decode(), "sha": "sha-" + clean},
            )
        if method == "PUT":
            if any(bad in clean for bad in self.reject):
                raise gh.GitHubError(422, "Sorry, the file is too large to be processed.")
            self.files[clean] = base64.b64decode(kwargs["json_body"]["content"])
            self.puts.append(clean)
            return FakeResponse(200, {"content": {"sha": "sha-" + clean}})
        if method == "DELETE":
            self.files.pop(clean, None)
            return FakeResponse(200, {})
        raise AssertionError(f"unexpected {method} {path}")


@pytest.fixture
def fake_github(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(gh, "_request", fake.request)
    monkeypatch.setattr(gh, "ensure_branch", lambda *a, **k: "sha")
    return fake


def media_dir(tmp_path, video_bytes=1000, **extra):
    media = tmp_path / "media"
    media.mkdir()
    (media / "video.mp4").write_bytes(b"\x00" * video_bytes)
    (media / "poster.jpg").write_bytes(b"\xff\xd8")
    for name, payload in extra.items():
        (media / name).write_bytes(payload)
    return media


def test_publish_embeds_small_video(tmp_path, fake_github):
    out = publish_entry_to_github("o/r", "t", meta(), media_dir(tmp_path), "https://release/video.mp4")
    assert out["ok"] is True
    assert out["entry"]["video_url"] == "media/clip-1/video.mp4"
    assert "media/clip-1/video.mp4" in fake_github.puts
    assert "media/clip-1/poster.jpg" in fake_github.puts
    assert out["count"] == 1


def test_publish_skips_oversized_video_and_keeps_entry(tmp_path, fake_github):
    big = int((MAX_EMBED_MB + 1) * 1e6)
    out = publish_entry_to_github("o/r", "t", meta(), media_dir(tmp_path, big), "https://release/video.mp4")
    assert out["entry"]["video_url"] == "https://release/video.mp4"
    assert out["entry"]["download_url"] == "https://release/video.mp4"
    assert "media/clip-1/video.mp4" not in fake_github.puts
    assert "media/pages/0001.json" in fake_github.puts


def test_publish_falls_back_when_api_rejects_the_video(tmp_path, fake_github):
    fake_github.reject = ["media/clip-1/video.mp4"]
    out = publish_entry_to_github("o/r", "t", meta(), media_dir(tmp_path), "https://release/video.mp4")
    assert out["ok"] is True
    assert out["entry"]["video_url"] == "https://release/video.mp4"
    assert out["count"] == 1


def test_publish_skips_zero_byte_caption_files(tmp_path, fake_github):
    media = media_dir(tmp_path, **{"captions.srt": b"", "captions.vtt": b"WEBVTT\n"})
    publish_entry_to_github("o/r", "t", meta(), media, "https://release/video.mp4")
    assert "media/clip-1/captions.vtt" in fake_github.puts
    assert "media/clip-1/captions.srt" not in fake_github.puts


def test_publish_requires_a_video_url_when_nothing_can_be_embedded(tmp_path, fake_github):
    big = int((MAX_EMBED_MB + 1) * 1e6)
    with pytest.raises(RuntimeError, match="too large"):
        publish_entry_to_github("o/r", "t", meta(), media_dir(tmp_path, big), "")


