from __future__ import annotations

from renderkit.gallery_index import build_manifest, ensure_manifest, insert_entry, page_path


def test_build_manifest_paginates():
    videos = [{"id": f"v{i}", "duration": 1.0, "created_at": str(i), "orientation": "vertical" if i % 2 else "horizontal"} for i in range(205)]
    manifest, pages = build_manifest(videos)
    assert manifest["version"] == 2
    assert manifest["page_count"] == 3
    assert [p["count"] for p in manifest["pages"]] == [100, 100, 5]
    assert len(pages) == 3
    assert manifest["stats"]["count"] == 205
    assert manifest["stats"]["vertical"] == 102


def test_insert_new_entry_and_replace():
    pages = {}
    def put(path, value): pages[path] = value
    def get(path): return pages.get(path)
    manifest, ps = ensure_manifest({"videos": [{"id": "a", "duration": 1.0, "created_at": "1"}]})
    for p in ps:
        put(page_path(p["page"]), p)
    manifest = insert_entry(manifest, {"id": "b", "duration": 2.0, "created_at": "2", "orientation": "vertical"}, get, put)
    assert manifest["stats"]["count"] == 2
    assert pages[page_path(1)]["videos"][0]["id"] == "b"
    manifest = insert_entry(manifest, {"id": "a", "duration": 5.0, "created_at": "3", "orientation": "horizontal"}, get, put)
    assert manifest["stats"]["count"] == 2
    assert manifest["stats"]["total_seconds"] == 7.0
    assert pages[page_path(1)]["videos"][1]["id"] == "a"


def test_cascade_overflow():
    pages = {}
    def put(path, value): pages[path] = value
    def get(path): return pages.get(path)
    manifest, ps = ensure_manifest(None)
    for p in ps:
        put(page_path(p["page"]), p)
    for i in range(101):
        manifest = insert_entry(manifest, {"id": f"v{i}", "duration": 1.0, "created_at": str(i)}, get, put)
    assert manifest["page_count"] == 2
    assert manifest["stats"]["count"] == 101
    assert len(pages[page_path(1)]["videos"]) == 100
    assert pages[page_path(2)]["videos"][0]["id"] == "v0"
