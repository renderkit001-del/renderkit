"""RenderKit command line interface."""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .config import setup_logging


def _read_optional_json(path: str) -> dict[str, Any] | None:
    """Read an optional JSON file; empty or invalid files become None with a warning."""
    if not path or not Path(path).exists() or Path(path).stat().st_size == 0:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception as e:  # noqa: BLE001
        from .config import LOG

        LOG.warning("ignoring invalid JSON file %s: %s", path, e)
        return None


def _cmd_init(args: argparse.Namespace) -> int:
    from .spec import Project

    out = Path(args.dir)
    out.mkdir(parents=True, exist_ok=True)
    width, height = (1080, 1920) if args.vertical else (1920, 1080)
    project = Project.model_validate(
        {
            "id": args.id,
            "title": args.title,
            "description": "A RenderKit video authored in HTML/CSS/JS.",
            "tags": ["renderkit"],
            "width": width,
            "height": height,
            "scenes": [
                {
                    "id": "intro",
                    "narration": "This is a RenderKit scene. Every visual here is plain HTML, CSS and JavaScript.",
                    "html": '<div class="hero"><h1>{{title}}</h1><p>HTML/CSS/JS, rendered frame by frame.</p></div>',
                    "css": ".hero{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;"
                    "padding:8%;background:radial-gradient(circle at 30% 20%,#123 0%,#05070c 60%);"
                    "color:#fff;font-family:system-ui,sans-serif}.hero h1{font-size:7vw;margin:0 0 2vh;"
                    "opacity:calc(.25 + .75 * var(--rk-beat,1))}"
                    ".hero p{font-size:2.2vw;color:#9fb0ca}",
                    "duration": 4.0,
                }
            ],
        }
    )
    (out / "project.json").write_text(project.model_dump_json(indent=2), encoding="utf-8")
    (out / "README.md").write_text(
        "# RenderKit project\n\n"
        "Edit `project.json` (scenes, narration, caption style), then:\n\n"
        "```bash\nrenderkit prepare project.json --bundle bundle\n"
        "renderkit chunk bundle --index 0 --out segment.mp4\n"
        "renderkit join bundle --segments . --out out\n```\n\n"
        "Or render the whole thing on one machine:\n\n"
        "```bash\nrenderkit render project.json --out out\n```\n",
        encoding="utf-8",
    )
    print(f"wrote {out / 'project.json'}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    import json

    from .spec import GRAPHIC_KINDS, load_graphic, load_project

    text = Path(args.project).read_text(encoding="utf-8")
    data = json.loads(text)
    if isinstance(data, dict) and data.get("kind") in GRAPHIC_KINDS and "slides" in data:
        gp = load_graphic(data)
        print(
            f"OK graphic: {gp.id} '{gp.title}' {gp.kind} {gp.width}x{gp.height}, "
            f"{len(gp.slides)} slide(s), transparent={gp.transparent}"
        )
        return 0
    project = load_project(args.project)
    print(f"OK: {project.id} '{project.title}' {project.width}x{project.height} {project.fps}fps, {len(project.scenes)} scenes")
    return 0


def _cmd_prepare(args: argparse.Namespace) -> int:
    from .render import prepare

    meta = prepare(
        args.project,
        args.bundle,
        max_chunk_seconds=args.max_chunk_seconds,
        max_chunks=args.max_chunks,
        image_workers=args.image_workers,
        force_images=args.force_images or bool(os.environ.get("RENDERKIT_FORCE_IMAGES")),
    )
    print(json.dumps({"ok": True, **{k: meta[k] for k in ("id", "duration", "frames", "chunks", "placeholders")}}, indent=2))
    return 0


def _cmd_chunk(args: argparse.Namespace) -> int:
    from .render import render_chunk

    info = render_chunk(args.bundle, args.index, Path(args.out))
    print(json.dumps({"ok": True, **info}, indent=2))
    return 0


def _cmd_join(args: argparse.Namespace) -> int:
    from .render import join

    instabox = _read_optional_json(args.instabox)
    report = join(args.bundle, args.segments, Path(args.out), release_tag=args.release_tag, instabox=instabox)
    print(json.dumps({"ok": True, **report}, indent=2))
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    from .render import render_full

    report = render_full(
        args.project, args.bundle, Path(args.out),
        force_images=args.force_images, chunk_workers=args.chunk_workers,
    )
    print(json.dumps({"ok": True, **report}, indent=2))
    return 0


def _cmd_sfx(args: argparse.Namespace) -> int:
    from .spec import RenderSettings, SfxEvent
    from .sfx import generate_sfx

    event = SfxEvent(
        name=args.name,
        prompt=args.prompt,
        duration=args.duration,
        volume=1.0,
        provider=args.provider,
        seed=args.seed,
        steps=args.steps,
    )
    import shutil

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    path, dur = generate_sfx(event, RenderSettings(), target.parent, cache=False)
    if path != target:
        shutil.move(str(path), target)
    print(json.dumps({"ok": True, "path": str(target), "duration": dur}, indent=2))
    return 0


def _cmd_graphic(args: argparse.Namespace) -> int:
    from .graphics import render_graphic

    meta = render_graphic(args.project, Path(args.out))
    print(json.dumps({"ok": True, **{k: meta[k] for k in ("id", "kind", "slide_count", "bytes", "preview")}}, indent=2))
    return 0


def _cmd_graphic_publish(args: argparse.Namespace) -> int:
    from .graphics import publish_graphic_to_github
    from .github import _token, repo_from_env

    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    instabox = _read_optional_json(args.instabox)
    out = publish_graphic_to_github(
        args.repo or repo_from_env(),
        args.token or _token(),
        meta,
        Path(args.dir),
        release_url=args.release_url,
        instabox=instabox,
    )
    print(json.dumps({"ok": True, **out}, indent=2))
    return 0


def _cmd_voices(args: argparse.Namespace) -> int:
    from .voice import list_voices

    voices = list_voices(args.model_dir)
    print(json.dumps({"count": len(voices), "voices": voices}, indent=2))
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import serve

    serve(host=args.host, port=args.port, path=args.path, token=args.token, stdio=args.stdio)
    return 0


def _cmd_instabox(args: argparse.Namespace) -> int:
    from .instabox import InstaBoxClient, cleanup_sandboxes, create_preview

    client = InstaBoxClient()
    if args.action == "upload":
        info = create_preview(client, Path(args.video), args.title, ttl_hours=args.ttl, name=args.name, template=args.template)
        print(json.dumps({"ok": True, **info}, indent=2))
    elif args.action == "cleanup":
        deleted = cleanup_sandboxes(client, prefix=args.prefix, max_age_hours=args.max_age, dry_run=args.dry_run)
        print(json.dumps({"ok": True, "deleted": deleted}, indent=2))
    elif args.action == "delete":
        client.delete_sandbox(args.id)
        print(json.dumps({"ok": True, "deleted": args.id}))
    elif args.action == "list":
        print(json.dumps(client.list_machines(), indent=2))
    else:
        print(json.dumps(client.health(), indent=2))
    return 0


def _cmd_trigger(args: argparse.Namespace) -> int:
    from .github import dispatch_render, wait_for_run

    info = dispatch_render(args.project, args.render_id)
    print(json.dumps(info, indent=2))
    if args.wait and info.get("run_id"):
        run = wait_for_run(info["run_id"], timeout=args.timeout)
        print(json.dumps({"status": run.get("status"), "conclusion": run.get("conclusion"), "url": run.get("html_url")}, indent=2))
        return 0 if run.get("conclusion") == "success" else 1
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    from .github import get_run, run_jobs

    run = get_run(args.run_id)
    jobs = run_jobs(args.run_id)
    print(json.dumps({"run": run, "jobs": [{"name": j.get("name"), "status": j.get("status"), "conclusion": j.get("conclusion")} for j in jobs]}, indent=2))
    return 0


def _cmd_gallery_add(args: argparse.Namespace) -> int:
    from .gallery import add_video_from_dir

    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    instabox = _read_optional_json(args.instabox)
    entry = add_video_from_dir(Path(args.pages), meta, Path(args.dir), release_url=args.release_url, instabox=instabox)
    print(json.dumps({"ok": True, **entry}, indent=2))
    return 0


def _cmd_gallery_publish(args: argparse.Namespace) -> int:
    from .gallery import publish_entry_to_github
    from .github import _token, repo_from_env

    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    instabox = _read_optional_json(args.instabox)
    entry = publish_entry_to_github(
        args.repo or repo_from_env(),
        args.token or _token(),
        meta,
        Path(args.dir),
        args.release_url,
        instabox,
        ui_dir=Path(args.gallery_src),
    )
    print(json.dumps({"ok": True, **entry}, indent=2))
    return 0


def _cmd_gallery_init(args: argparse.Namespace) -> int:
    from .gallery import init_pages

    init_pages(Path(args.pages), Path(args.gallery_src))
    print("gallery initialized")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="renderkit",
        description="RenderKit v9: HTML/CSS/JS scenes -> 60fps video with code-drawn visuals (rk.vec/rk.human), a 28-emotion mood layer, AI background music, agent-authored transitions, beat sync, voice, captions and unlimited AI SFX.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--log-level", default="INFO")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="write a starter project")
    p.add_argument("dir")
    p.add_argument("--id", default="my-video")
    p.add_argument("--title", default="My RenderKit video")
    p.add_argument("--vertical", action="store_true")
    p.set_defaults(func=_cmd_init)

    p = sub.add_parser("validate", help="validate a project.json")
    p.add_argument("project")
    p.set_defaults(func=_cmd_validate)

    p = sub.add_parser("prepare", help="images + voice + captions + timeline bundle")
    p.add_argument("project")
    p.add_argument("--bundle", required=True)
    p.add_argument("--max-chunk-seconds", type=float)
    p.add_argument("--max-chunks", type=int)
    p.add_argument("--image-workers", type=int)
    p.add_argument("--force-images", action="store_true", help="bypass the image/fallback cache")
    p.set_defaults(func=_cmd_prepare)

    p = sub.add_parser("chunk", help="render one chunk into a segment")
    p.add_argument("bundle")
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=_cmd_chunk)

    p = sub.add_parser("join", help="concat segments, mux audio, poster, report")
    p.add_argument("bundle")
    p.add_argument("--segments", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--release-tag", default="")
    p.add_argument("--instabox", default="")
    p.set_defaults(func=_cmd_join)

    p = sub.add_parser("render", help="prepare + render all chunks + join on this machine")
    p.add_argument("project")
    p.add_argument("--out", required=True)
    p.add_argument("--bundle", default="bundle")
    p.add_argument("--force-images", action="store_true", help="bypass the image cache")
    p.add_argument("--chunk-workers", type=int,
                   help="opt into parallel chunk renders (default: sequential = byte-identical reruns; "
                        "parallel trades that for wall time)")
    p.set_defaults(func=_cmd_render)

    p = sub.add_parser("sfx", help="generate a sound effect")
    p.add_argument("prompt")
    p.add_argument("--duration", type=float, default=2.0)
    p.add_argument("--out", default="sfx.wav")
    p.add_argument("--name", default="sfx")
    p.add_argument("--provider", choices=["stable-audio"], default="stable-audio")
    p.add_argument("--steps", type=int, default=8)
    p.add_argument("--seed", type=int, default=None)
    p.set_defaults(func=_cmd_sfx)

    p = sub.add_parser("graphic", help="render a social graphic pack")
    p.add_argument("project")
    p.add_argument("--out", required=True)
    p.set_defaults(func=_cmd_graphic)

    p = sub.add_parser("graphic-publish", help="publish a graphic pack to gh-pages via the GitHub API")
    p.add_argument("--meta", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--release-url", default="")
    p.add_argument("--instabox", default="")
    p.add_argument("--repo", default="")
    p.add_argument("--token", default="")
    p.set_defaults(func=_cmd_graphic_publish)

    p = sub.add_parser("voices", help="list Kokoro voices")
    p.add_argument("--model-dir")
    p.set_defaults(func=_cmd_voices)

    p = sub.add_parser("mcp", help="run the MCP server (stdio or HTTP)")
    p.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--path", default="/mcp")
    p.add_argument("--token", default="", help="optional bearer token for HTTP")
    p.add_argument("--stdio", action="store_true")
    p.set_defaults(func=_cmd_mcp)

    p = sub.add_parser("instabox", help="InstaBox preview sandboxes")
    p.add_argument("action", choices=["upload", "cleanup", "delete", "list", "health"])
    p.add_argument("--video", default="")
    p.add_argument("--title", default="RenderKit video")
    p.add_argument("--ttl", type=float, default=6.0)
    p.add_argument("--name")
    p.add_argument("--template")
    p.add_argument("--prefix", default="renderkit-")
    p.add_argument("--max-age", type=float, default=6.0)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--id", default="")
    p.set_defaults(func=_cmd_instabox)

    p = sub.add_parser("trigger", help="dispatch a render to GitHub Actions")
    p.add_argument("project")
    p.add_argument("--render-id", required=True)
    p.add_argument("--wait", action="store_true")
    p.add_argument("--timeout", type=int, default=7200)
    p.set_defaults(func=_cmd_trigger)

    p = sub.add_parser("status", help="GitHub Actions run status")
    p.add_argument("--run-id", required=True)
    p.set_defaults(func=_cmd_status)

    p = sub.add_parser("gallery-add", help="merge a rendered video into the Pages gallery")
    p.add_argument("--pages", required=True)
    p.add_argument("--meta", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--release-url", default="")
    p.add_argument("--instabox", default="")
    p.set_defaults(func=_cmd_gallery_add)

    p = sub.add_parser("gallery-publish", help="publish a rendered video to gh-pages via the GitHub API")
    p.add_argument("--meta", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--release-url", required=True)
    p.add_argument("--instabox", default="")
    p.add_argument("--gallery-src", default="gallery")
    p.add_argument("--repo", default="")
    p.add_argument("--token", default="")
    p.set_defaults(func=_cmd_gallery_publish)

    p = sub.add_parser("gallery-init", help="initialize a Pages gallery")
    p.add_argument("--pages", required=True)
    p.add_argument("--gallery-src", default="gallery")
    p.set_defaults(func=_cmd_gallery_init)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(getattr(args, "log_level", None))
    func: Callable[[argparse.Namespace], int] | None = getattr(args, "func", None)
    if not func:
        parser.print_help()
        return 2
    try:
        return func(args)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except Exception as e:  # noqa: BLE001
        if getattr(args, "log_level", "INFO").upper() == "DEBUG":
            traceback.print_exc()
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
