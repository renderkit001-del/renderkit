"""Scalable gallery index: a manifest plus 100-entry pages.

A gallery with 100,000 videos must not ship a 50MB JSON file to the browser.
`media/index.json` is a small manifest (stats + page list); each page holds up
to 100 entries. The UI loads page 1 and fetches more only while scrolling.

Legacy indexes that still contain an inline `videos` array are migrated on the
first publish. The UI supports both formats during the transition.
"""
from __future__ import annotations

import copy
from typing import Any, Callable

PAGE_SIZE = 100


def page_path(n: int) -> str:
    return f"media/pages/{n:04d}.json"


def build_manifest(videos: list[dict[str, Any]], page_size: int = PAGE_SIZE) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    pages: list[dict[str, Any]] = []
    for i in range(0, len(videos), page_size):
        pages.append({"page": len(pages) + 1, "videos": videos[i : i + page_size]})
    manifest = {
        "version": 2,
        "page_size": page_size,
        "page_count": len(pages),
        "pages": [
            {"file": page_path(p["page"]), "count": len(p["videos"])} for p in pages
        ],
        "stats": {
            "count": len(videos),
            "total_seconds": round(sum(float(v.get("duration") or 0) for v in videos), 2),
            "vertical": sum(1 for v in videos if v.get("orientation") == "vertical"),
            "horizontal": sum(1 for v in videos if v.get("orientation") != "vertical"),
        },
        "updated_at": videos[0].get("created_at") if videos else None,
    }
    return manifest, pages


def ensure_manifest(index: dict[str, Any] | None) -> tuple[dict[str, Any], list[dict[str, Any]] | None]:
    """Return (manifest, pages_to_upload). pages_to_upload is None when already v2."""
    if index and index.get("version") == 2:
        return index, None
    videos = (index or {}).get("videos", []) if index else []
    manifest, pages = build_manifest(videos)
    return manifest, pages


def _new_page(n: int) -> dict[str, Any]:
    return {"page": n, "videos": []}


def insert_entry(
    manifest: dict[str, Any],
    entry: dict[str, Any],
    get_page: Callable[[str], dict[str, Any] | None],
    put_page: Callable[[str, dict[str, Any]], None],
) -> dict[str, Any]:
    """Insert at the front, cascading overflow to later pages. Replaces same id in place."""
    manifest = copy.deepcopy(manifest)
    page_size = int(manifest.get("page_size") or PAGE_SIZE)
    page_count = int(manifest.get("page_count") or len(manifest.get("pages", [])) or 0)
    if page_count == 0:
        manifest["pages"] = [{"file": page_path(1), "count": 0}]
        manifest["page_count"] = 1
        page_count = 1

    # Replace an existing id in place.
    for i in range(page_count):
        path = manifest["pages"][i]["file"]
        page = get_page(path) or _new_page(i + 1)
        for j, v in enumerate(page.get("videos", [])):
            if v.get("id") == entry["id"]:
                old_duration = float(v.get("duration") or 0)
                page["videos"][j] = entry
                put_page(path, page)
                stats = manifest["stats"]
                stats["total_seconds"] = round(
                    float(stats.get("total_seconds") or 0) - old_duration + float(entry.get("duration") or 0), 2
                )
                if v.get("orientation") != entry.get("orientation"):
                    if v.get("orientation") == "vertical":
                        stats["vertical"] = max(0, int(stats.get("vertical") or 0) - 1)
                        stats["horizontal"] = int(stats.get("horizontal") or 0) + 1
                    else:
                        stats["horizontal"] = max(0, int(stats.get("horizontal") or 0) - 1)
                        stats["vertical"] = int(stats.get("vertical") or 0) + 1
                manifest["updated_at"] = entry.get("created_at")
                return manifest

    # Insert at the front of page 1 and cascade overflow.
    overflow = [entry]
    for i in range(page_count):
        path = manifest["pages"][i]["file"]
        page = get_page(path) or _new_page(i + 1)
        videos = overflow + page.get("videos", [])
        overflow = videos[page_size:]
        page["videos"] = videos[:page_size]
        manifest["pages"][i]["count"] = len(page["videos"])
        put_page(path, page)
        if not overflow:
            break
    while overflow:
        page_count += 1
        page = _new_page(page_count)
        videos = overflow
        overflow = videos[page_size:]
        page["videos"] = videos[:page_size]
        put_page(page_path(page_count), page)
        manifest["pages"].append({"file": page_path(page_count), "count": len(page["videos"])})
    manifest["page_count"] = page_count
    stats = manifest["stats"]
    stats["count"] = sum(p["count"] for p in manifest["pages"])
    stats["total_seconds"] = round(float(stats.get("total_seconds") or 0) + float(entry.get("duration") or 0), 2)
    if entry.get("orientation") == "vertical":
        stats["vertical"] = int(stats.get("vertical") or 0) + 1
    else:
        stats["horizontal"] = int(stats.get("horizontal") or 0) + 1
    manifest["updated_at"] = entry.get("created_at")
    return manifest


def page_numbers(manifest: dict[str, Any]) -> list[int]:
    return list(range(1, int(manifest.get("page_count") or 0) + 1))
