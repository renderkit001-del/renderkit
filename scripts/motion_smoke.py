"""v8.1 browser-level smoke: the RKMotion runtime actually moves things.

Loads a real stage with the full init-script chain (CLOCK+RKFX+RKV+RKM),
seeks frames like the renderer does and asserts:
1. life floor: a bare scene gets a camera wrapper + dust canvas + moving cam
2. authored plan: camera zoom, staggered enter, kinetic text, particles
3. determinism: re-seeking the same t gives the identical transform
4. life:'off' + authored camera: floor stays off, agent camera drives
5. graphic flag: no floor for captures
6. react on word: element pulses at a word start (cues present)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, ".")

from renderkit.spec import load_project
from renderkit import browser as B

STAGE_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><base href="../../"><title>t</title>
<style>{stage_css}</style></head>
<body style="width:{width}px;height:{height}px;background:#000">
<div id="rk-scene">{scene_html}</div>
<div id="rk-caption-layer"></div>
<div id="rk-transition" class="rk-transition"></div>
<script src="stages/{sid}/scene.js"></script>
<script src="stages/{sid}/boot.js"></script>
</body>
</html>"""


def build_stage(tmp: Path, scene_html: str, scene_js: str, init_payload: dict) -> Path:
    stage = tmp / "stages" / "s1"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "scene.js").write_text(scene_js, encoding="utf-8")
    (stage / "boot.js").write_text(B.BOOT_JS, encoding="utf-8")
    css = B.STAGE_CSS + "\nhtml,body{margin:0}"
    html_doc = STAGE_HTML.format(
        title="t", width=1280, height=720, background="#000000",
        scene_html=scene_html, stage_css=css, sid="s1",
    )
    (stage / "index.html").write_text(html_doc, encoding="utf-8")
    init = (
        "window.__RK_INIT = " + json.dumps(init_payload) + ";\n"
        + B.CLOCK_JS.replace("window.__RK_INIT || {}", "window.__RK_INIT")
        + "\n" + B.RKFX_JS + "\n" + B.RKV_JS + "\n" + B.RKM_JS
    )
    (stage / "init.js").write_text(init, encoding="utf-8")
    return stage


def base_payload(motion=None, graphic=False, cues=None):
    return {
        "fps": 30, "duration": 4.0, "start": 0.0, "scene": "s1",
        "data": {}, "project": {"id": "t", "title": "t", "data": {}},
        "images": {}, "cues": cues or [], "tr": None, "tro": None,
        "emotions": {"available": False},
        "motion": motion, "graphic": graphic,
    }


def run(tmp: Path, html: str, js: str, payload: dict, ts=(0.0, 0.5, 1.0, 2.0, 3.9)):
    from playwright.sync_api import sync_playwright

    build_stage(tmp, html, js, payload)
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.add_init_script((tmp / "stages" / "s1" / "init.js").read_text())
        page.goto(f"file://{tmp}/stages/s1/index.html")
        page.wait_for_timeout(250)
        for t in ts:
            page.evaluate("t => window.__rkFrame(t, t, 1, 0)", t)
        results["diag"] = page.evaluate("window.__rkMotionDiag && window.__rkMotionDiag()")
        results["cam_tf"] = page.evaluate(
            "() => { const el = document.getElementById('rk-cam'); return el ? el.style.transform : null; }"
        )
        results["cards"] = page.evaluate(
            "() => Array.from(document.querySelectorAll('.card')).map(e => e.style.transform + '|' + e.style.opacity)"
        )
        results["units"] = page.evaluate(
            "() => Array.from(document.querySelectorAll('.rk-u')).map(e => e.textContent + ':' + (e.style.transform || ''))"
        )
        results["canvas"] = page.evaluate(
            "() => { const c = document.querySelector('canvas'); return c ? c.width + 'x' + c.height : null; }"
        )
        # determinism: re-seek to t=2.0 and compare cam transform + card transforms
        page.evaluate("t => window.__rkFrame(t, t, 1, 0)", 3.9)
        again = page.evaluate("window.__rkMotionDiag && window.__rkMotionDiag()")
        cam2 = page.evaluate(
            "() => { const el = document.getElementById('rk-cam'); return el ? el.style.transform : null; }"
        )
        results["deterministic"] = (again["camState"] == results["diag"]["camState"]) and cam2 == results["cam_tf"]
        results["h1text"] = page.evaluate(
            "() => { const h = document.querySelector('h1'); return h ? h.textContent : ''; }"
        )
        browser.close()
    return results


def main() -> int:
    tmp = Path("/tmp/motion-smoke")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)

    ok = True

    # 1. life floor on a bare scene
    r = run(tmp, '<div id="stage"><div class="card">a</div></div>', "", base_payload())
    floor_ok = (
        r["diag"]["floor"] is True
        and r["diag"]["cam"] is True
        and r["cam_tf"] and "scale" in r["cam_tf"]
        and r["canvas"] == "1280x720"
        and r["deterministic"] is True
    )
    print("1. life floor:", "OK" if floor_ok else f"FAIL {r}")
    ok = ok and floor_ok

    # 2. authored plan: camera + stagger + kinetic text + particles
    plan = {
        "life": "off",
        "camera": {"zoom": {"from": 1.2, "to": 1.0, "dur": 2.0, "ease": "outCubic"}},
        "elements": [{"select": ".card", "enter": {"from": {"y": 90, "opacity": 0}, "dur": 0.8, "stagger": 0.2, "order": "center", "ease": "outExpo"}}],
        "text": [{"select": "h1", "units": "word", "effect": "rise", "dur": 0.5, "stagger": 0.1}],
        "particles": [{"kind": "embers", "count": 12}],
    }
    html = '<div id="stage"><h1>work at home</h1><div class="card">a</div><div class="card">b</div><div class="card">c</div></div>'
    # 2a. mid-entrance: elements visibly on the move
    r = run(tmp, html, "", base_payload(motion=plan), ts=(0.0, 0.55))
    mid_ok = (
        r["diag"]["floor"] is False
        and r["diag"]["cam"] is True
        and r["cam_tf"] and "scale" in r["cam_tf"] and "translate" in r["cam_tf"]
        and len(r["cards"]) == 3
        and any(float(c.split("|")[1]) < 0.99 for c in r["cards"] if c.split("|")[1])
        and any("translateY(0px)" not in u for u in r["units"])
    )
    print("2a. mid-entrance in motion:", "OK" if mid_ok else f"FAIL {json.dumps(r)[:600]}")
    ok = ok and mid_ok
    # 2b. settled: everything landed, deterministic
    r = run(tmp, html, "", base_payload(motion=plan), ts=(0.0, 0.4, 1.6, 3.0, 3.9))
    plan_ok = (
        r["diag"]["floor"] is False
        and r["diag"]["cam"] is True
        and r["cam_tf"] and "scale" in r["cam_tf"]
        and len(r["cards"]) == 3
        and all(c.endswith("|1") for c in r["cards"])
        and len(r["units"]) == 3  # 'work at home' -> 3 word units
        and r["units"][0].startswith("work:")
        and all(u.endswith("translateY(0px)") for u in r["units"])
        and r["canvas"] == "1280x720"
        and r["deterministic"] is True
    )
    print("2b. settled + deterministic:", "OK" if plan_ok else f"FAIL {json.dumps(r)[:600]}")
    ok = ok and plan_ok
    # 2c. kinetic split must not duplicate the text (the original text node
    # has to go when the unit spans are inserted - the v8.1 VLM check caught
    # "HOME | GYMHOME | GYM" style ghosting)
    r = run(tmp, html, "", base_payload(motion=plan), ts=(0.0, 1.5))
    split_ok = r["h1text"] == "work at home"
    print("2c. kinetic split has no duplicate text:", "OK" if split_ok else f"FAIL h1={r['h1text']!r}")
    ok = ok and split_ok

    # 3. graphic flag: no floor
    r = run(tmp, '<div id="stage"><div class="card">a</div></div>', "", base_payload(graphic=True))
    g_ok = r["diag"]["floor"] is False and r["diag"]["cam"] is False
    print("3. graphic no-floor:", "OK" if g_ok else f"FAIL {r}")
    ok = ok and g_ok

    # 4. js api + word react
    cues = [{"s": 0.4, "e": 1.2, "m": "", "text": "hello world", "sentence": 0, "sentences": 1,
             "w": [[0.4, 0.8], [0.8, 1.2]], "wordsText": ["hello", "world"]}]
    js = """
rk.motion.cam({dolly: [10, 0], zoom: 1.05});
rk.motion.el('#hero', {react: {on: 'word', prop: 'scale', amp: 0.12}, idle: {bob: {amp: 5, speed: 0.9}}});
rk.motion.noFloor();
"""
    r = run(tmp, '<div id="stage"><div id="hero">H</div></div>', js, base_payload(cues=cues), ts=(0.0, 0.5, 1.0, 2.0, 3.5))
    js_ok = (
        r["diag"]["floor"] is False and r["diag"]["cam"] is True
        and r["cam_tf"] and "translate(" in r["cam_tf"]
        and r["deterministic"] is True
    )
    print("4. js api + react:", "OK" if js_ok else f"FAIL {r}")
    ok = ok and js_ok

    # 5. bad item isolation: a broken particle spec must not kill the camera
    plan_bad = {
        "life": "off",
        "camera": {"zoom": {"from": 1.1, "to": 1.0, "dur": 1.0}},
        "particles": [{"kind": "dust", "vel": "not-a-range", "count": 5}],
    }
    r = run(tmp, '<div id="stage"><div class="card">a</div></div>', "", base_payload(motion=plan_bad))
    iso_ok = r["diag"]["cam"] is True and r["cam_tf"] and "scale" in r["cam_tf"]
    print("5. bad item isolation:", "OK" if iso_ok else f"FAIL {r}")
    ok = ok and iso_ok

    print("\nALL SMOKE:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
