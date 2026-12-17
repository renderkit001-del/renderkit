"""Debug: why does the payoff confetti not show? Load the real example plan
in a browser stage exactly like the renderer does, tick through the scene,
then inspect __rkMotionDiag, the canvas tree and canvas pixel content."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from renderkit import browser as B  # noqa: E402

example = json.loads(Path("examples/boy-home-vs-gym.json").read_text())
scene = [s for s in example["scenes"] if s["id"] == "payoff"][0]
plan = scene["motion"]

STAGE_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><base href="../../"><title>t</title>
<style>{stage_css}</style><style>{caption_css}</style></head>
<body style="width:1920px;height:1080px;background:#000">
<div id="rk-scene">{scene_html}</div>
<div id="rk-caption-layer"></div>
<div id="rk-transition" class="rk-transition"></div>
<script src="stages/payoff/scene.js"></script>
<script src="stages/payoff/boot.js"></script>
</body></html>"""


def main() -> int:
    tmp = Path("/tmp/motion-debug")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    stage = tmp / "stages" / "payoff"
    stage.mkdir(parents=True)
    (stage / "scene.js").write_text(scene["js"], encoding="utf-8")
    (stage / "boot.js").write_text(B.BOOT_JS, encoding="utf-8")
    (stage / "index.html").write_text(STAGE_HTML.format(
        stage_css=B.STAGE_CSS + "\n" + scene["css"], caption_css="", scene_html=scene["html"]),
        encoding="utf-8")
    payload = {
        "fps": 30, "duration": 7.0, "start": 0.0, "scene": "payoff",
        "data": {}, "project": {"id": "boy", "title": "boy", "data": {}},
        "images": {}, "cues": [], "tr": None, "tro": None,
        "emotions": {"available": False}, "motion": plan, "graphic": False,
    }
    init = (
        "window.__RK_INIT = " + json.dumps(payload) + ";\n"
        + B.CLOCK_JS.replace("window.__RK_INIT || {}", "window.__RK_INIT")
        + "\n" + B.RKFX_JS + "\n" + B.RKV_JS + "\n" + B.RKM_JS
    )
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.add_init_script(init)
        page.goto(f"file://{tmp}/stages/payoff/index.html")
        page.wait_for_timeout(250)
        for t in (0.0, 0.5, 1.5, 3.0, 5.5, 6.9):
            page.evaluate("t => window.__rkFrame(t, t, 1, 0)", t)
        diag = page.evaluate("window.__rkMotionDiag && window.__rkMotionDiag()")
        print("diag:", json.dumps(diag))
        canvases = page.evaluate(
            "() => Array.from(document.querySelectorAll('canvas')).map(c => {"
            " const ctx = c.getContext('2d'); const d = ctx.getImageData(0,0,c.width,c.height).data;"
            " let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 8) n++;"
            " return {w: c.width, h: c.height, z: c.style.zIndex, parent: c.parentElement.id,"
            "         lit: n, style: c.getAttribute('style')}; })"
        )
        print("canvases:", json.dumps(canvases, indent=1))
        if errors:
            print("console errors:", errors[:5])
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
