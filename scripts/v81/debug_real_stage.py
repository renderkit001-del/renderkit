"""Replicate render_chunk's exact environment for the payoff scene and find
where the confetti disappears (real cues + transition cfg + emotions + HTTP)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from renderkit import browser as B  # noqa: E402
from renderkit.captions import load_cues  # noqa: E402
from renderkit.browser import transition_params_resolved  # noqa: E402
from renderkit.spec import load_project  # noqa: E402
from renderkit.transitions import resolve_scene_transitions  # noqa: E402
from renderkit.browser import scene_cues, read_manifest, read_asset_manifest, build_stage, _init_script, _Server  # noqa: E402

BUNDLE = Path("/tmp/v81-renders/boy-bundle")
SCENE_ID = sys.argv[1] if len(sys.argv) > 1 else "payoff"
LOCAL_T = float(sys.argv[2]) if len(sys.argv) > 2 else 4.5


def main() -> int:
    project = load_project(BUNDLE / "project.json")
    timeline = json.loads((BUNDLE / "timeline.json").read_text())["scenes"]
    chunks = json.loads((BUNDLE / "chunks.json").read_text())["chunks"]
    cues = load_cues(BUNDLE)
    manifest = read_manifest(BUNDLE)
    asset_manifest = read_asset_manifest(BUNDLE)
    scene_transitions = resolve_scene_transitions(project)
    idx = next(i for i, s in enumerate(project.scenes) if s.id == SCENE_ID)
    timing = timeline[idx]
    print("scene timings:", {k: v for k, v in timing.items()})
    stage_cues = scene_cues(cues, timing, project.fps, project.captions.html)
    build_stage(project, project.scenes[idx], timing, manifest, BUNDLE, asset_manifest)
    emotions = json.loads((BUNDLE / "emotions.json").read_text()) if (BUNDLE / "emotions.json").exists() else {"available": False}
    tr_cfg = scene_transitions[idx]
    images = {n: e["path"] for n, e in manifest.get(SCENE_ID, {}).items()}
    init = _init_script(project, project.scenes[idx], timing, images, stage_cues,
                        tr_cfg["in"], tr_cfg["out"],
                        (emotions.get("scenes") or {}).get(SCENE_ID) or {"available": False})
    chunk = next(c for c in chunks if idx in c["scene_indices"])
    n_frames = timing["frames"]
    server = _Server(BUNDLE)
    from playwright.sync_api import sync_playwright
    from PIL import Image
    import io
    import numpy as np

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            "--force-color-profile=srgb", "--hide-scrollbars", "--disable-lcd-text",
            "--font-render-hinting=none", "--disable-dev-shm-usage"])
        context = browser.new_context(viewport={"width": project.width, "height": project.height}, device_scale_factor=1)
        page = context.new_page()
        page.add_init_script(init)
        page.goto(f"http://127.0.0.1:{server.port}/stages/{SCENE_ID}/index.html", wait_until="load")
        deadline_pts = 0
        while deadline_pts < 100:
            if page.evaluate("window.__rkReady === true"):
                break
            page.wait_for_timeout(0.15)
            deadline_pts += 1
        has_tr = bool(project.transition) or any(s.transition for s in project.scenes)
        # seek to LOCAL_T exactly like the loop does
        f = int(LOCAL_T * project.fps)
        t = f / project.fps
        if has_tr:
            pin, pout = transition_params_resolved(tr_cfg["in"], tr_cfg["out"], n_frames, f, project.fps)
        else:
            pin, pout = 1.0, 0.0
        print(f"frame {f} t={t} pin={pin:.3f} pout={pout:.3f}")
        page.evaluate("([t, tc, pin, pout]) => window.__rkFrame(t, tc, pin, pout)", [t, t, pin, pout])
        diag = page.evaluate("window.__rkMotionDiag && window.__rkMotionDiag()")
        print("diag:", json.dumps(diag))
        canv = page.evaluate(
            "() => Array.from(document.querySelectorAll('canvas')).map(c => {"
            "const ctx = c.getContext('2d'); const d = ctx.getImageData(0,0,c.width,c.height).data;"
            "let n=0; for (let i=3;i<d.length;i+=4) if (d[i]>8) n++; return [c.width, c.height, c.style.zIndex, c.parentElement.id, n];})")
        print("canvases [w,h,z,parent,lit]:", canv)
        png = page.screenshot(type="png")
        im = np.asarray(Image.open(io.BytesIO(png)).convert("HSV"), dtype=float)
        sat, val = im[..., 1] / 255, im[..., 2] / 255
        vivid = ((sat > 0.45) & (val > 0.5))
        print("screenshot vivid px:", int(vivid.sum()), "| right-half:", int(vivid[:, 960:].sum()))
        errs = []
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        browser.close()
    server.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
