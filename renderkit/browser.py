"""Chromium frame renderer with a deterministic virtual clock.

Every animation in a scene must be a function of time. RenderKit freezes real
time: requestAnimationFrame, setTimeout/setInterval, performance.now and
Date.now run on a virtual clock, CSS animations are paused and seeked, and each
frame is captured at exactly t = frame / fps. Two renders of the same project
are therefore byte-identical, and 60fps is exact.

Scene JS may freely use any framework that animates through rAF or timers
(GSAP, Three.js, canvas, WebGL, plain CSS keyframes).
"""
from __future__ import annotations

import functools
import html
import http.server
import json
import shutil
import socketserver
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .assets import read_asset_manifest, read_manifest, resolve_asset_tokens, resolve_image_tokens
from .captions import active_word_index, cue_index_at, load_cues, render_caption_html
from .config import LOG
from .encode import VideoEncoder
from .spec import Project, Scene, load_project

CLOCK_JS = r"""
(() => {
  const INIT = window.__RK_INIT || {};
  const RK = window.__RK = {
    t: 0, frame: 0, fps: INIT.fps || 60, duration: INIT.duration || 0,
    scene: INIT.scene || '', data: INIT.data || {}, project: INIT.project || {},
    images: INIT.images || {}, error: null
  };
  let nowSec = 0, rafQueue = [], timers = [], nextId = 1;
  const EPOCH = 1735689600000;
  const stamp = () => nowSec * 1000;
  try { performance.now = stamp; } catch (e) {}
  try { Date.now = () => EPOCH + stamp(); } catch (e) {}
  const define = (name, fn) => {
    try { Object.defineProperty(window, name, { value: fn, configurable: true, writable: true }); }
    catch (e) { try { window[name] = fn; } catch (e2) {} }
  };
  define('requestAnimationFrame', (cb) => { rafQueue.push(cb); return nextId++; });
  define('cancelAnimationFrame', (id) => { rafQueue = rafQueue.filter((_, i) => i !== id - 1); return; });
  define('setTimeout', (cb, ms = 0, ...args) => {
    const id = nextId++;
    timers.push({ id, due: nowSec + Math.max(0, ms) / 1000, cb, args, interval: null });
    return id;
  });
  define('setInterval', (cb, ms = 0, ...args) => {
    const id = nextId++;
    timers.push({ id, due: nowSec + Math.max(0, ms) / 1000, cb, args, interval: Math.max(0, ms) / 1000 });
    return id;
  });
  define('clearTimeout', (id) => { timers = timers.filter(x => x.id !== id); });
  define('clearInterval', (id) => { timers = timers.filter(x => x.id !== id); });

  function fireRaf() {
    const queue = rafQueue; rafQueue = [];
    for (const cb of queue) { try { cb(stamp()); } catch (e) { console.error(e); } }
  }
  function fireTimers(target) {
    for (let n = 0; n < 10000; n++) {
      timers.sort((a, b) => a.due - b.due);
      const hit = timers.find(x => x.due <= target + 1e-9);
      if (!hit) break;
      if (hit.interval) hit.due += hit.interval; else timers = timers.filter(x => x !== hit);
      try { hit.cb.apply(null, hit.args); } catch (e) { console.error(e); }
    }
  }
  function pauseCssAnimations(t) {
    try {
      document.getAnimations().forEach(a => {
        try { a.pause(); a.currentTime = t * 1000; } catch (e) {}
      });
    } catch (e) {}
  }
  window.__rkSeek = (t) => {
    RK.duration = RK.duration || t;
    const dt = 1 / RK.fps;
    let guard = 0;
    while (nowSec + 1e-9 < t && guard++ < 100000) {
      const step = Math.min(dt, t - nowSec);
      nowSec += step;
      fireRaf();
      fireTimers(nowSec);
    }
    nowSec = t;
    RK.t = t; RK.frame = Math.round(t * RK.fps);
    window.rk = window.rk || {};
    window.rk.t = RK.t; window.rk.frame = RK.frame; window.rk.fps = RK.fps;
    fireRaf();
    fireTimers(t);
    pauseCssAnimations(t);
    return RK.t;
  };
  window.__rkCaptionMarkup = '';
  window.__rkSetCaption = (markup) => {
    window.__rkCaptionMarkup = markup || '';
    const el = document.getElementById('rk-caption-layer');
    if (el) el.innerHTML = window.__rkCaptionMarkup;
  };
  window.__rkSetActiveWord = (idx) => {
    const el = document.getElementById('rk-caption-layer');
    if (el) el.querySelectorAll('.rk-w').forEach((w, i) => w.classList.toggle('rk-active', i === idx));
    if (typeof window.__rkCaptionHook === 'function') {
      try { window.__rkCaptionHook(window.__rkCaptionMarkup, idx); } catch (e) { console.error(e); }
    }
  };
  window.__rkSetFade = (alpha) => {
    const el = document.getElementById('rk-transition');
    if (el) el.style.opacity = String(alpha);
  };
  window.__rkTransition = (type, pin, pout) => {
    const el = document.getElementById('rk-scene');
    const overlayEl = document.getElementById('rk-transition');
    if (!el) return;
    if (type === 'custom') {
      // Fully agent-authored transition: the engine only publishes progress.
      // CSS custom properties (readable by any rule) plus an optional JS hook
      // give the agent complete freedom; the engine imposes no preset look.
      try {
        document.documentElement.style.setProperty('--rk-pin', String(pin));
        document.documentElement.style.setProperty('--rk-pout', String(pout));
      } catch (e) {}
      if (typeof window.__rkTransitionCustom === 'function') {
        // Keep the overlay container visible; the agent's own HTML/CSS/JS
        // decides what is seen (set before the call so a hook value wins).
        if (overlayEl) overlayEl.style.opacity = '1';
        try { window.__rkTransitionCustom(pin, pout, el, overlayEl); } catch (e) { console.error(e); }
        return;
      }
      // No hook: reveal the agent's overlay like a dip so the HTML/CSS alone
      // still reads as an entrance/exit.
      window.__rkSetFade(Math.max(1 - pin, pout));
      return;
    }
    let opacity = 1;
    let transform = 'none';
    let clip = 'none';
    let overlay = 0;
    if (type === 'dip') {
      overlay = Math.max(1 - pin, pout);
    } else if (type === 'fade') {
      opacity = Math.min(pin, 1 - pout);
    } else if (type === 'slide') {
      const x = (1 - pin) * 100 - pout * 100;
      transform = `translateX(${x}%)`;
    } else if (type === 'zoom') {
      const scale = 1.08 - 0.08 * pin + pout * 0.08;
      transform = `scale(${scale})`;
      opacity = Math.min(1, 1 - pout * 0.2);
    } else if (type === 'wipe') {
      clip = `inset(0 ${(1 - pin) * 100}% 0 0)`;
      if (pout > 0) clip = `inset(0 0 0 ${pout * 100}%)`;
    }
    el.style.opacity = String(opacity);
    el.style.transform = transform;
    el.style.clipPath = clip === 'none' ? 'none' : clip;
    window.__rkSetFade(overlay);
  };
  window.rk = {
    t: 0, frame: 0, fps: RK.fps, duration: RK.duration,
    scene: RK.scene, data: RK.data, project: RK.project, images: RK.images
  };
  window.addEventListener('error', (e) => {
    RK.error = (e.error && e.error.stack) ? String(e.error.stack) : String(e.message || 'script error');
    window.__rkError = RK.error;
  });
  window.addEventListener('unhandledrejection', (e) => {
    RK.error = String((e.reason && e.reason.stack) || e.reason || 'promise rejection');
    window.__rkError = RK.error;
  });
})();
"""

BOOT_JS = r"""
(async () => {
  try {
    await document.fonts.ready;
    await Promise.all(Array.from(document.images).map(img => img.decode().catch(() => {})));
  } catch (e) { console.warn('rk boot', e); }
  window.__rkReady = true;
})();
"""

STAGE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<base href="../../">
<title>{title}</title>
<style>{stage_css}</style>
<style>{caption_css}</style>
<style>{transition_css}</style>
</head>
<body style="width:{width}px;height:{height}px;background:{background}">
<div id="rk-scene">{scene_html}</div>
<div id="rk-caption-layer"></div>
<div id="rk-transition" class="rk-transition" style="background:{transition_color}">{transition_html}</div>
<script src="stages/{sid}/scene.js"></script>
<script src="stages/{sid}/caption.js"></script>
<script src="stages/{sid}/transition.js"></script>
<script src="stages/{sid}/boot.js"></script>
</body>
</html>
"""

STAGE_CSS = """html,body{margin:0;padding:0;overflow:hidden}
*{box-sizing:border-box}
*,*::before,*::after{animation-play-state:paused!important}
#rk-scene{position:absolute;inset:0;overflow:hidden;transform-origin:center;will-change:transform,opacity,clip-path}
#rk-caption-layer{position:absolute;inset:0;pointer-events:none;z-index:9999}
.rk-transition{position:absolute;inset:0;pointer-events:none;z-index:10000;opacity:0}
img{display:block}
"""


def apply_tokens(
    text: str,
    project: Project,
    scene: Scene,
    manifest: dict[str, Any],
    asset_manifest: dict[str, Any] | None = None,
) -> str:
    text = resolve_image_tokens(text, scene.id, manifest)
    if asset_manifest:
        text = resolve_asset_tokens(text, asset_manifest)
    replacements = {
        "{{title}}": html.escape(project.title),
        "{{description}}": html.escape(project.description),
        "{{project_id}}": project.id,
        "{{scene_id}}": scene.id,
        "{{width}}": str(project.width),
        "{{height}}": str(project.height),
        "{{fps}}": str(project.fps),
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text


def build_stage(
    project: Project,
    scene: Scene,
    scene_timing: dict[str, Any],
    manifest: dict[str, Any],
    bundle: Path,
    asset_manifest: dict[str, Any] | None = None,
) -> Path:
    """Write a self-contained stage directory for one scene."""
    stage_dir = bundle / "stages" / scene.id
    stage_dir.mkdir(parents=True, exist_ok=True)
    scene_html = apply_tokens(scene.html, project, scene, manifest, asset_manifest)
    scene_css = apply_tokens(scene.css, project, scene, manifest, asset_manifest)
    scene_js = apply_tokens(scene.js, project, scene, manifest, asset_manifest)

    (stage_dir / "scene.js").write_text(scene_js, encoding="utf-8")
    (stage_dir / "caption.js").write_text(project.captions.js, encoding="utf-8")
    (stage_dir / "boot.js").write_text(BOOT_JS, encoding="utf-8")
    tr = project.transition
    # A custom transition paints itself: the overlay container must stay
    # transparent so the agent's own html/css is the only thing added on top.
    # The dip colour only matters for the built-in primitives.
    transition_color = (tr.color if tr and tr.type != "custom" else "transparent")
    transition_html = ""
    transition_css = ""
    transition_js = ""
    if tr and tr.type == "custom":
        # The transition is authored from scratch by the agent: overlay HTML,
        # CSS (free to use --rk-pin/--rk-pout) and an optional JS hook.
        transition_html = apply_tokens(tr.html, project, scene, manifest, asset_manifest)
        transition_css = apply_tokens(tr.css, project, scene, manifest, asset_manifest)
        transition_js = apply_tokens(tr.js, project, scene, manifest, asset_manifest)
    (stage_dir / "transition.js").write_text(transition_js, encoding="utf-8")
    html_doc = STAGE_HTML.format(
        title=html.escape(project.title),
        width=project.width,
        height=project.height,
        background=scene.background,
        scene_html=scene_html,
        stage_css=STAGE_CSS + "\n" + scene_css,
        caption_css=project.captions.css,
        transition_css=transition_css,
        transition_color=transition_color,
        transition_html=transition_html,
        sid=scene.id,
    )
    index = stage_dir / "index.html"
    index.write_text(html_doc, encoding="utf-8")
    return index


def _init_script(project: Project, scene: Scene, timing: dict[str, Any], images: dict[str, str]) -> str:
    payload = {
        "fps": project.fps,
        "duration": timing["duration"],
        "scene": scene.id,
        "data": scene.data,
        "project": {"id": project.id, "title": project.title, "data": project.data},
        "images": images,
    }
    return CLOCK_JS.replace("window.__RK_INIT || {}", json.dumps(payload))


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:  # noqa: D401
        return


class _Server:
    """Local HTTP server for bundle assets (file:// blocks fetch for some APIs)."""

    def __init__(self, directory: Path):
        handler = functools.partial(_QuietHandler, directory=str(directory))
        self.httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:  # noqa: BLE001
            pass


def transition_params(project: Project, n_frames: int, frame: int, fps: int) -> tuple[str, float, float]:
    """(type, progress_in, progress_out) for a frame.

    ``pin`` reaches 0 on the first frame and 1 ``d`` frames in; ``pout``
    reaches exactly 1.0 on the scene's final frame, so a dip out of scene A
    and the dip into scene B meet at full coverage with no one-frame pop.
    """
    tr = project.transition
    if not tr:
        return "none", 1.0, 0.0
    d = min(max(1, int(round(tr.duration * fps))), max(1, n_frames // 2))
    pin = min(1.0, frame / d)
    pout = min(1.0, max(0.0, (frame - (n_frames - 1 - d)) / d))
    return tr.type, pin, pout


def transition_alpha(project: Project, n_frames: int, frame: int, fps: int) -> float:
    """Overlay opacity for dip/fade (kept for callers/tests)."""
    tr = project.transition
    if not tr or tr.type not in ("dip", "fade"):
        return 0.0
    kind, pin, pout = transition_params(project, n_frames, frame, fps)
    if kind == "dip":
        return max(1.0 - pin, pout)
    return 0.0


def caption_time(timing: dict[str, Any], local_t: float, fps: int) -> float:
    """Global caption time for a scene-local timestamp."""
    return int(timing["start_frame"]) / fps + local_t


def render_chunk(
    bundle: Path,
    chunk_index: int,
    out_path: Path,
    progress: Callable[[dict[str, Any]], None] | None = None,
    jpeg_quality: int | None = None,
    keep_stage: bool = False,
) -> dict[str, Any]:
    """Render one chunk (one or more whole scenes) into an H.264 segment."""
    from playwright.sync_api import sync_playwright

    started = time.time()
    project = load_project(bundle / "project.json")
    timeline = json.loads((bundle / "timeline.json").read_text(encoding="utf-8"))
    chunks = json.loads((bundle / "chunks.json").read_text(encoding="utf-8"))["chunks"]
    chunk = chunks[chunk_index]
    scene_timings = timeline["scenes"]
    cues = load_cues(bundle)
    manifest = read_manifest(bundle)
    asset_manifest = read_asset_manifest(bundle)
    fps = project.fps
    fmt = project.render.screenshot_format
    quality = jpeg_quality or project.render.jpeg_quality

    # Pre-build every stage for this chunk before launching the browser.
    for idx in chunk["scene_indices"]:
        scene = project.scenes[idx]
        images = {n: e["path"] for n, e in manifest.get(scene.id, {}).items()}
        build_stage(project, scene, scene_timings[idx], manifest, bundle, asset_manifest)

    server = _Server(bundle)
    encoder = VideoEncoder(
        out_path,
        fps=fps,
        width=project.width,
        height=project.height,
        settings=project.render,
        input_format="jpeg" if fmt == "jpeg" else "png",
        jpeg_quality=quality,
    )
    frames_written = 0
    render_error: BaseException | None = None
    try:
        with sync_playwright() as p:
            LOG.debug("launching chromium")
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--force-color-profile=srgb",
                    "--hide-scrollbars",
                    "--disable-lcd-text",
                    "--font-render-hinting=none",
                    "--disable-dev-shm-usage",
                ],
            )
            LOG.debug("chromium launched")
            context = browser.new_context(
                viewport={"width": project.width, "height": project.height},
                device_scale_factor=1,
            )
            LOG.debug("context created")
            for idx in chunk["scene_indices"]:
                scene = project.scenes[idx]
                timing = scene_timings[idx]
                images = {n: e["path"] for n, e in manifest.get(scene.id, {}).items()}
                page = context.new_page()
                page.add_init_script(_init_script(project, scene, timing, images))
                LOG.debug("page created for scene %s", scene.id)
                page.goto(f"http://127.0.0.1:{server.port}/stages/{scene.id}/index.html", wait_until="load")
                LOG.debug("page loaded scene %s", scene.id)
                # Do NOT use wait_for_function here: its default polling uses rAF,
                # which the virtual clock parks until the first seek. Poll via evaluate.
                deadline = time.time() + 60
                ready = False
                while time.time() < deadline:
                    err = page.evaluate("window.__rkError || null")
                    if err:
                        raise RuntimeError(f"scene '{scene.id}' JavaScript error:\n{err}")
                    if page.evaluate("window.__rkReady === true"):
                        ready = True
                        break
                    time.sleep(0.15)
                if not ready:
                    raise RuntimeError(f"scene '{scene.id}' never became ready (image/font load timeout)")

                n_frames = int(timing["frames"])
                last_cue = -2
                last_active = -2
                scene_t0 = time.time()
                for f in range(n_frames):
                    t = f / fps
                    page.evaluate("t => window.__rkSeek(t)", t)
                    # animations use scene-local time; captions use global time
                    tc = caption_time(timing, t, fps)
                    ci = cue_index_at(cues, tc)
                    if ci != last_cue:
                        if ci >= 0:
                            markup = render_caption_html(cues[ci], project.captions.html)
                            active = active_word_index(cues[ci], tc)
                            page.evaluate(
                                "([m, a]) => { window.__rkSetCaption(m); window.__rkSetActiveWord(a); }",
                                [markup, active],
                            )
                        else:
                            page.evaluate("() => window.__rkSetCaption('')")
                            active = -1
                        last_cue, last_active = ci, active
                    else:
                        active = active_word_index(cues[ci], tc) if ci >= 0 else -1
                        if active != last_active:
                            page.evaluate("a => window.__rkSetActiveWord(a)", active)
                            last_active = active
                    if project.transition:
                        page.evaluate(
                            "([t, a, b]) => window.__rkTransition(t, a, b)",
                            list(transition_params(project, n_frames, f, fps)),
                        )
                    # Give the compositor one real frame to commit the seeked CSS
                    # animation state before capturing. This keeps renders
                    # deterministic under CPU load.
                    page.wait_for_timeout(2)
                    png = page.screenshot(
                        type="jpeg" if fmt == "jpeg" else "png",
                        quality=quality if fmt == "jpeg" else None,
                        caret="hide",
                        animations="allow",
                    )
                    encoder.write(png)
                    frames_written += 1
                    if progress and (f % 20 == 0 or f == n_frames - 1):
                        elapsed = max(1e-6, time.time() - scene_t0)
                        progress(
                            {
                                "chunk": chunk_index,
                                "scene": scene.id,
                                "frame": f + 1,
                                "frames": n_frames,
                                "frames_total": frames_written,
                                "fps_render": round((f + 1) / elapsed, 2),
                                "elapsed_s": round(time.time() - started, 1),
                            }
                        )
                page.close()
                if not keep_stage:
                    shutil.rmtree(bundle / "stages" / scene.id, ignore_errors=True)
            context.close()
            browser.close()
    except BaseException as e:  # noqa: BLE001
        render_error = e
        raise
    finally:
        try:
            info = encoder.close()
        except Exception as e:  # noqa: BLE001
            if render_error is None:
                raise
            LOG.error("encoder cleanup failed after render error: %s", e)
            info = {}
        server.close()
    info["frames"] = frames_written
    info["elapsed_s"] = round(time.time() - started, 2)
    return info
