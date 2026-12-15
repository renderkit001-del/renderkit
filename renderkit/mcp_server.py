"""MCP server: give any AI agent full control of RenderKit over a URL.

Tools let an agent write a whole video (script -> scenes -> image prompts),
render it on GitHub Actions (or locally), watch it, inspect the gallery, and
create temporary InstaBox previews. Run locally over stdio, or as a public
streamable-HTTP endpoint on any host (see README for the Cloudflare Worker).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from .config import LOG, cache_dir, now_iso
from .spec import Project, load_project


def _build_server(host: str, port: int, path: str, stateless: bool = True):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP(
        "renderkit",
        instructions=(
            "RenderKit turns a project spec into a 60fps video with HTML/CSS/JS scenes, "
            "AI images, Kokoro voice and Whisper captions. Start by authoring a Project: "
            "scenes with html/css/js, narration and image prompts. Then call render_video. "
            "Use list_videos/get_video to fetch results from the gallery. Nothing is templated: "
            "every visual is the agent's own HTML/CSS/JS."
        ),
        stateless_http=stateless,
        host=host,
        port=port,
        streamable_http_path=path,
        json_response=False,
    )

    @server.tool()
    def renderkit_validate_spec(project: dict) -> str:
        """Validate a RenderKit project spec without rendering. Returns the parsed summary or the exact errors."""
        try:
            p = load_project(project)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
        return json.dumps(
            {
                "ok": True,
                "id": p.id,
                "title": p.title,
                "orientation": p.orientation,
                "width": p.width,
                "height": p.height,
                "fps": p.fps,
                "scenes": [s.id for s in p.scenes],
                "voice": p.voice.voice if p.voice.provider == "kokoro" else "silent",
                "captions": p.captions.enabled,
            },
            ensure_ascii=False,
        )

    @server.tool()
    def renderkit_render_video(
        project: dict,
        render_id: str = "",
        wait: bool = False,
        wait_timeout_seconds: int = 2400,
    ) -> str:
        """Render a full video from a project spec.

        The spec is committed to the render-jobs branch and a GitHub Actions
        workflow renders it in parallel chunks at 60fps, publishes the video to
        the gallery (GitHub Pages) and a release. Set wait=True to block until
        the video is ready and return its gallery URLs.
        """
        try:
            parsed = load_project(project)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
        render_id = (render_id or parsed.id).strip().lower()
        mode = os.environ.get("RENDERKIT_MCP_MODE", "github").lower()
        if mode == "local":
            return _render_local(parsed, Path(cache_dir()) / "outputs" / parsed.id)
        from .github import dispatch_render, wait_for_run

        info = dispatch_render(parsed.model_dump(mode="json"), render_id)
        if not wait or not info.get("run_id"):
            return json.dumps({"ok": True, **info}, ensure_ascii=False)
        run = wait_for_run(info["run_id"], timeout=wait_timeout_seconds)
        conclusion = run.get("conclusion")
        out = {
            "ok": conclusion == "success",
            "run_id": info["run_id"],
            "run_url": run.get("html_url"),
            "conclusion": conclusion,
        }
        if conclusion == "success":
            entry = _find_gallery_entry(parsed.id, attempts=8)
            if entry:
                out["video"] = entry
        return json.dumps(out, ensure_ascii=False)

    @server.tool()
    def renderkit_render_status(run_id: str) -> str:
        """Get a GitHub Actions render run status and its jobs."""
        from .github import get_run, run_jobs

        run = get_run(run_id)
        jobs = run_jobs(run_id)
        return json.dumps(
            {
                "id": run.get("id"),
                "status": run.get("status"),
                "conclusion": run.get("conclusion"),
                "url": run.get("html_url"),
                "jobs": [
                    {"name": j.get("name"), "status": j.get("status"), "conclusion": j.get("conclusion")}
                    for j in jobs
                ],
            },
            ensure_ascii=False,
        )

    @server.tool()
    def renderkit_list_videos() -> str:
        """List every video in the public gallery (GitHub Pages) with URLs and metadata."""
        return json.dumps(_gallery_index(), ensure_ascii=False)

    @server.tool()
    def renderkit_get_video(video_id: str) -> str:
        """Get one gallery video by id (video URL, poster, captions, InstaBox preview)."""
        entry = _find_gallery_entry(video_id)
        return json.dumps(entry or {"ok": False, "error": f"video '{video_id}' not found"}, ensure_ascii=False)

    @server.tool()
    def renderkit_generate_image(prompt: str, width: int = 1920, height: int = 1080) -> str:
        """Generate an image with Cloudflare Workers AI and return its local path and size."""
        from .assets import generate_image

        import hashlib

        key = hashlib.sha1(f"{prompt}|{width}|{height}".encode()).hexdigest()[:16]
        out = cache_dir() / "images" / f"mcp-{key}.jpg"
        res = generate_image(prompt, width, height, out)
        return json.dumps(
            {
                "path": str(res.path),
                "width": res.width,
                "height": res.height,
                "provider": res.provider,
                "model": res.model,
                "placeholder": res.placeholder,
            },
            ensure_ascii=False,
        )

    @server.tool()
    def renderkit_generate_voice(text: str, voice: str = "af_heart", speed: float = 1.0) -> str:
        """Synthesize narration with local Kokoro TTS (no API key) and return the WAV path."""
        from .voice import synthesize

        out = cache_dir() / "voice" / f"{int(time.time() * 1000)}.wav"
        dur = synthesize(text, out, voice=voice, speed=speed)
        return json.dumps({"path": str(out), "duration": round(dur, 3), "voice": voice}, ensure_ascii=False)

    @server.tool()
    def renderkit_generate_sfx(prompt: str, duration: float = 2.0, provider: str = "procedural") -> str:
        """Generate a sound effect (procedural zero-key synthesis, or stable-audio with HF_TOKEN)."""
        from .spec import RenderSettings, SfxEvent
        from .sfx import generate_sfx

        out = cache_dir() / "sfx" / f"mcp-{int(time.time() * 1000)}.wav"
        settings = RenderSettings(sfx_provider="procedural" if provider == "auto" else provider)
        event = SfxEvent(name="sfx", prompt=prompt, duration=max(0.25, min(11.0, duration)), provider=provider)
        path, dur = generate_sfx(event, settings, out.parent)
        return json.dumps({"path": str(path), "duration": round(dur, 3), "provider": provider}, ensure_ascii=False)

    @server.tool()
    def renderkit_transcribe(audio_path: str, model: str = "base.en") -> str:
        """Transcribe an audio file locally with faster-whisper, returning word timestamps."""
        from .captions import transcribe_words

        words = transcribe_words(Path(audio_path), model)
        return json.dumps({"count": len(words), "words": words[:400]}, ensure_ascii=False)

    @server.tool()
    def renderkit_create_graphic(
        project: dict,
        graphic_id: str = "",
        wait: bool = False,
        wait_timeout_seconds: int = 2400,
    ) -> str:
        """Render a social graphic pack (Instagram carousel/single, YouTube thumbnail/banner, logo).

        The spec is committed to render-jobs and a GitHub Actions graphics job renders it.
        Set RENDERKIT_MCP_MODE=local to render on this machine instead.
        """
        try:
            from .spec import GraphicProject, load_graphic

            gp = load_graphic(project)
            graphic_id = (graphic_id or gp.id).strip().lower()
            mode = os.environ.get("RENDERKIT_MCP_MODE", "github").lower()
            if mode == "local":
                from .graphics import render_graphic

                out = Path(cache_dir()) / "graphics" / graphic_id
                meta = render_graphic(gp.model_dump(mode="json"), out)
                return json.dumps({"ok": True, "mode": "local", **meta}, ensure_ascii=False)
            from .github import dispatch_graphic, wait_for_run

            info = dispatch_graphic(gp.model_dump(mode="json"), graphic_id)
            if not wait or not info.get("run_id"):
                return json.dumps({"ok": True, **info}, ensure_ascii=False)
            run = wait_for_run(info["run_id"], timeout=wait_timeout_seconds)
            out = {"ok": run.get("conclusion") == "success", **info, "conclusion": run.get("conclusion"), "run_url": run.get("html_url")}
            if out["ok"]:
                entry = _find_graphic_entry(gp.id)
                if entry:
                    out["graphic"] = entry
            return json.dumps(out, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @server.tool()
    def renderkit_list_graphics() -> str:
        """List every graphic pack in the public gallery."""
        return json.dumps(_graphics_index(), ensure_ascii=False)

    @server.tool()
    def renderkit_get_graphic(graphic_id: str) -> str:
        """Get one graphic pack by id."""
        entry = next((g for g in _graphics_index().get("graphics", []) if g.get("id") == graphic_id), None)
        return json.dumps(entry or {"ok": False, "error": f"graphic '{graphic_id}' not found"}, ensure_ascii=False)

    @server.tool()
    def renderkit_instabox_upload(video_path: str, title: str = "RenderKit video", ttl_hours: float = 6.0) -> str:
        """Upload a rendered video to a temporary InstaBox sandbox and return a public watch URL."""
        from .instabox import InstaBoxClient, create_preview

        try:
            info = create_preview(InstaBoxClient(), Path(video_path), title, ttl_hours=ttl_hours)
            return json.dumps({"ok": True, **info}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @server.tool()
    def renderkit_instabox_cleanup(max_age_hours: float = 6.0, dry_run: bool = False) -> str:
        """Delete old renderkit InstaBox sandboxes to free storage."""
        from .instabox import InstaBoxClient, cleanup_sandboxes

        try:
            deleted = cleanup_sandboxes(InstaBoxClient(), max_age_hours=max_age_hours, dry_run=dry_run)
            return json.dumps({"ok": True, "deleted": deleted}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @server.tool()
    def renderkit_voices() -> str:
        """List available Kokoro voices."""
        from .voice import list_voices

        voices = list_voices()
        return json.dumps({"count": len(voices), "voices": voices}, ensure_ascii=False)

    @server.tool()
    def renderkit_gallery_stats() -> str:
        """Aggregate gallery stats (video count, total duration, orientation split)."""
        from .gallery import stats

        idx = _gallery_index()
        return json.dumps({"stats": stats(idx), "updated_at": idx.get("updated_at")}, ensure_ascii=False)

    @server.resource("gallery://index")
    def gallery_index_resource() -> str:
        """The full gallery index as JSON."""
        return json.dumps(_gallery_index(), ensure_ascii=False)

    return server


def _render_local(project: Project, out_dir: Path) -> str:
    from .render import render_full

    out_dir.mkdir(parents=True, exist_ok=True)
    report = render_full(project.model_dump(mode="json"), out_dir / "bundle", out_dir)
    return json.dumps({"ok": True, "mode": "local", **report}, ensure_ascii=False)


_INDEX_CACHE: dict[str, Any] = {"ts": 0.0, "data": {"videos": []}}
_PAGE_CACHE: dict[int, dict[str, Any]] = {}
_GRAPHICS_CACHE: dict[str, Any] = {"ts": 0.0, "data": {"graphics": []}}


def _gallery_manifest() -> dict[str, Any]:
    import requests

    from .github import repo_from_env

    now = time.time()
    if now - _INDEX_CACHE["ts"] < 20:
        return _INDEX_CACHE["data"]
    url = f"https://raw.githubusercontent.com/{repo_from_env()}/gh-pages/media/index.json"
    try:
        r = requests.get(url, timeout=(10, 30), headers={"Cache-Control": "no-cache"})
        data = r.json() if r.status_code == 200 else {"videos": [], "error": f"HTTP {r.status_code}"}
    except Exception as e:  # noqa: BLE001
        data = {"videos": [], "error": str(e)}
    _INDEX_CACHE["ts"] = now
    _INDEX_CACHE["data"] = data
    return data


def _gallery_page(n: int, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    import requests

    from .github import repo_from_env

    if n in _PAGE_CACHE:
        return _PAGE_CACHE[n]
    manifest = manifest or _gallery_manifest()
    pages = manifest.get("pages") or []
    meta = pages[n - 1] if 1 <= n <= len(pages) else None
    if not meta:
        return {"videos": []}
    url = f"https://raw.githubusercontent.com/{repo_from_env()}/gh-pages/{meta['file']}"
    try:
        data = requests.get(url, timeout=(10, 30), headers={"Cache-Control": "no-cache"}).json()
    except Exception:  # noqa: BLE001
        data = {"videos": []}
    _PAGE_CACHE[n] = data
    return data


def _gallery_index() -> dict[str, Any]:
    manifest = _gallery_manifest()
    if manifest.get("version") == 2 and manifest.get("pages"):
        first = _gallery_page(1, manifest)
        return {
            **manifest,
            "videos": first.get("videos", []),
            "page": 1,
            "note": f"page 1 of {manifest.get('page_count', 1)}; load more pages for older videos",
        }
    return manifest


def _graphics_index() -> dict[str, Any]:
    import requests

    from .github import repo_from_env

    now = time.time()
    if now - _GRAPHICS_CACHE["ts"] < 20:
        return _GRAPHICS_CACHE["data"]
    url = f"https://raw.githubusercontent.com/{repo_from_env()}/gh-pages/media/graphics.json"
    try:
        r = requests.get(url, timeout=(10, 30), headers={"Cache-Control": "no-cache"})
        data = r.json() if r.status_code == 200 else {"graphics": [], "error": f"HTTP {r.status_code}"}
    except Exception as e:  # noqa: BLE001
        data = {"graphics": [], "error": str(e)}
    _GRAPHICS_CACHE["ts"] = now
    _GRAPHICS_CACHE["data"] = data
    return data


def _find_graphic_entry(graphic_id: str, attempts: int = 6) -> dict[str, Any] | None:
    for _ in range(attempts):
        entry = next((g for g in _graphics_index().get("graphics", []) if g.get("id") == graphic_id), None)
        if entry:
            return entry
        time.sleep(5)
        _GRAPHICS_CACHE["ts"] = 0.0
    return None


def _find_gallery_entry(video_id: str, attempts: int = 6) -> dict[str, Any] | None:
    for _ in range(attempts):
        manifest = _gallery_manifest()
        if manifest.get("version") == 2 and manifest.get("pages"):
            for n in range(1, int(manifest.get("page_count") or 0) + 1):
                page = _gallery_page(n, manifest)
                entry = next((v for v in page.get("videos", []) if v.get("id") == video_id), None)
                if entry:
                    return entry
        else:
            entry = next((v for v in manifest.get("videos", []) if v.get("id") == video_id), None)
            if entry:
                return entry
        time.sleep(5)
        _INDEX_CACHE["ts"] = 0.0
        _INDEX_CACHE["data"] = {"videos": []}
        _PAGE_CACHE.clear()
    return None


def serve(
    host: str = "0.0.0.0",
    port: int = 8000,
    path: str = "/mcp",
    token: str = "",
    stdio: bool = False,
) -> None:
    """Run the MCP server over stdio or streamable HTTP (with optional bearer token)."""
    server = _build_server(host=host, port=port, path=path, stateless=not stdio)
    if stdio:
        server.run(transport="stdio")
        return
    import uvicorn

    app = server.streamable_http_app()
    if token:
        from starlette.responses import JSONResponse

        class BearerAuth:
            def __init__(self, app, token: str):
                self.app = app
                self.token = token

            async def __call__(self, scope, receive, send):
                if scope["type"] == "http":
                    headers = dict(scope.get("headers") or [])
                    auth = headers.get(b"authorization", b"").decode("latin-1")
                    if auth != f"Bearer {token}":
                        resp = JSONResponse({"error": "unauthorized"}, status_code=401)
                        await resp(scope, receive, send)
                        return
                await self.app(scope, receive, send)

        app = BearerAuth(app, token)
        LOG.info("MCP HTTP endpoint with bearer token: http://%s:%s%s", host, port, path)
    else:
        LOG.info("MCP HTTP endpoint (no token): http://%s:%s%s", host, port, path)
    uvicorn.run(app, host=host, port=port, log_level="info")
