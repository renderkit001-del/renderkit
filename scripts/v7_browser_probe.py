"""v7 browser probe: sentence layer, beatSwap and the transition library.

Loads a real stage page (CLOCK_JS + RKFX injected exactly like render_chunk)
in headless Chromium and drives __rkFrame by hand across:

1. the sentence layer - rk.sentence indexes, --rk-sentence CSS var and
   __rkSentenceHook must fire exactly at sentence boundaries (linear cue
   timing on a silent project, so no TTS/whisper is needed for the probe);
2. beatSwap - the container's children must become one visible panel per
   sentence, crossfading on sentence change;
3. the transition library - every built-in type must style the scene and the
   overlay deterministically, be a visual no-op at pin=1/pout=0, and never
   throw a JS error;
4. per-scene transitions - scene 2's entrance config must drive scene 2's
   first frames while scene 1's exit uses the same (incoming) config.

Exit code 0 = every probe green.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.sync_api import sync_playwright  # noqa: E402

from renderkit.browser import _init_script, build_stage, scene_cues  # noqa: E402
from renderkit.captions import build_project_cues  # noqa: E402
from renderkit.spec import Captions, load_project  # noqa: E402
from renderkit.timeline import compute_timeline  # noqa: E402
from renderkit.transitions import TRANSITION_TYPES, resolve_scene_transitions  # noqa: E402
from renderkit.browser import transition_params_resolved  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

NARRATION = (
    "The first sentence sets the hook. The second sentence turns the idea. "
    "A third sentence proves the point. The last sentence closes the loop."
)

PROJECT = {
    "id": "v7-probe",
    "title": "v7 probe",
    "voice": {"provider": "none"},
    "captions": {"enabled": True, "max_words": 4, "max_chars": 30, "min_duration": 0.5},
    "scenes": [
        {
            "id": "s1",
            "duration": 8.0,
            "narration": NARRATION,
            "html": (
                '<div id="panels" data-rk-swap="random">'
                "<div>ONE</div><div>TWO</div><div>THREE</div><div>FOUR</div>"
                "</div>"
            ),
            "css": "#panels div{display:grid;place-items:center;font:900 80px system-ui;color:#fff}",
            "background": "#0b1020",
        },
    ],
}


def main() -> int:
    project = load_project(PROJECT)
    bundle = ROOT / "bundle-v7-probe"
    (bundle / "stages").mkdir(parents=True, exist_ok=True)
    timings = compute_timeline(project)
    voice_files: dict[str, Path] = {}
    cue_info = build_project_cues(project, timings, voice_files, bundle)
    cues = cue_info["cues"]
    # verify the sentence metadata came out of the cue builder
    sentences = sorted({c["sentence"] for c in cues})
    assert sentences == [0, 1, 2, 3], f"probe project must have 4 sentences, got {sentences}"

    timing = {
        "start_frame": 0,
        "frames": timings[0].frames,
        "duration": timings[0].duration,
        "index": 0,
    }
    scene = project.scenes[0]
    local = scene_cues(cues, timing, project.fps, project.captions.html)
    stage = build_stage(project, scene, timing, {}, bundle)

    init = _init_script(project, scene, timing, {}, local)
    failures: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 640, "height": 360})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(init)
        page.goto(stage.as_uri())
        page.wait_for_function("window.__rkReady === true", timeout=15000)

        # ---- 1. sentence layer --------------------------------------------
        # NOTE: the registration must NOT evaluate to a function - Playwright
        # CALLS any evaluate expression whose result is a function, which
        # would fire the hook once with undefined.
        page.evaluate(
            "(() => { window.__rkSentenceHook = (i, s) => {"
            " window.__hits = (window.__hits||[]).concat([i]); }; })()"
        )
        payload_starts = []
        seen = set()
        for c in local:
            if c["sentence"] not in seen:
                seen.add(c["sentence"])
                payload_starts.append(round(c["s"] + 0.02, 3))
        # t=0: before the first sentence everything is idle
        page.evaluate("([t]) => window.__rkFrame(t, t, 1, 0)", [0.0])
        if page.evaluate("rk.sentence.index") != -1:
            failures.append("before the first cue rk.sentence.index must be -1")
        # monotonic drive through all four sentences
        for idx, s in enumerate(payload_starts):
            page.evaluate("([t]) => window.__rkFrame(t, t, 1, 0)", [s])
            got = page.evaluate("rk.sentence.index")
            if got != idx:
                failures.append(f"sentence index at t={s}: expected {idx}, got {got}")
            var = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--rk-sentence').trim()")
            if var != str(idx):
                failures.append(f"--rk-sentence at t={s}: expected {idx}, got {var!r}")
            # between sentences the previous one stays active (visual keeps up)
            if idx == 1:
                page.evaluate("([t]) => window.__rkFrame(t, t, 1, 0)", [s + 1.0])
                gap_idx = page.evaluate("rk.sentence.index")
                if gap_idx != 1:
                    failures.append(f"gap after sentence 1 must keep sentence 1 active, got {gap_idx}")
        hue = page.evaluate("rk.sentence.hue")
        if not isinstance(hue, int) or not 0 <= hue < 360:
            failures.append(f"sentence hue must be 0..359, got {hue!r}")
        hits = page.evaluate("window.__hits || []")
        if hits != [0, 1, 2, 3]:
            failures.append(f"__rkSentenceHook fired {hits}, expected [0, 1, 2, 3]")

        # ---- 2. beatSwap ----------------------------------------------------
        # mid-crossfade both panels have opacity > 0 (THREE exiting, FOUR entering)
        page.evaluate("([t]) => window.__rkFrame(t, t, 1, 0)", [payload_starts[3] + 0.15])
        ops = page.evaluate(
            "Array.from(document.querySelectorAll('#panels div')).map((el) => parseFloat(el.style.opacity || '0'))"
        )
        if not (ops[3] > 0.2 and ops[2] > 0.2):
            failures.append(f"crossfade opacities at sentence 3: {ops}")
        # after the exit window only the active panel is visible
        page.evaluate("([t]) => window.__rkFrame(t, t, 1, 0)", [payload_starts[3] + 0.6])
        vis = page.evaluate(
            "Array.from(document.querySelectorAll('#panels div')).map((el) => el.textContent + ':' + el.style.visibility)"
        )
        if vis != ["ONE:hidden", "TWO:hidden", "THREE:hidden", "FOUR:visible"]:
            failures.append(f"beatSwap visibility after crossfade: {vis}")
        # GEOMETRY: a static container must fill the stage, not collapse - the
        # active panel has to cover most of the frame or the swap is invisible
        geo = page.evaluate(
            "(() => { const c = document.getElementById('panels');"
            " const a = c.children[3]; const cr = c.getBoundingClientRect();"
            " const ar = a.getBoundingClientRect();"
            " return JSON.stringify({cw: cr.width, ch: cr.height, aw: ar.width, ah: ar.height}); })()"
        )
        g = json.loads(geo)
        if g["ch"] < 300 or g["ah"] < 300 or g["aw"] < 600:
            failures.append(
                f"beatSwap container collapsed ({g['cw']}x{g['ch']}) / active panel {g['aw']}x{g['ah']}: "
                "panels must fill the stage to be visible"
            )

        # ---- 3. transition library ------------------------------------------
        SNAP_JS = (
            "JSON.stringify({o: document.getElementById('rk-scene').style.opacity,"
            " t: document.getElementById('rk-scene').style.transform,"
            " c: document.getElementById('rk-scene').style.clipPath,"
            " f: document.getElementById('rk-scene').style.filter,"
            " vo: document.getElementById('rk-transition').style.opacity,"
            " vi: document.getElementById('rk-transition').style.backgroundImage,"
            " vc: document.getElementById('rk-transition').style.backgroundSize,"
            " vp: document.getElementById('rk-transition').style.clipPath})"
        )
        for ttype in TRANSITION_TYPES:
            cfg = {"type": ttype, "duration": 0.5, "color": "#123456", "color2": "#ff8800",
                   "dir": "left", "ease": "outCubic", "easeOut": "inQuad", "soft": 0.5, "amount": 0.5}
            # sample several mid-progress points: strobe/glitch blink between
            # steps, so a single sample could legitimately be a no-op
            snaps = []
            for mid in (0.15, 0.35, 0.5, 0.65):
                page.evaluate("([cfg, p]) => window.__rkTransition(cfg, cfg, p, 0)", [cfg, mid])
                snaps.append(page.evaluate(SNAP_JS))
            changed = any(
                v not in ("", "1", "none", "0")
                for snap in snaps for v in json.loads(snap).values()
            )
            if not changed:
                failures.append(f"{ttype}: mid-transition snapshots look inert: {snaps}")
            page.evaluate("([cfg]) => window.__rkTransition(cfg, cfg, 1, 0)", [cfg])
            neutral = json.loads(page.evaluate(SNAP_JS))
            if neutral["o"] not in ("", "1"):
                failures.append(f"{ttype}: entrance complete must leave opacity 1, got {neutral['o']!r}")
            if neutral["t"] not in ("", "none"):
                failures.append(f"{ttype}: entrance complete must leave transform none, got {neutral['t']!r}")
            if neutral["c"] not in ("", "none"):
                failures.append(f"{ttype}: entrance complete must leave clip none, got {neutral['c']!r}")
            if neutral["f"] not in ("", "none"):
                failures.append(f"{ttype}: entrance complete must leave filter none, got {neutral['f']!r}")
            if neutral["vo"] not in ("", "0"):
                failures.append(f"{ttype}: entrance complete must leave overlay at 0, got {neutral['vo']!r}")
            if neutral["vp"] not in ("", "none"):
                failures.append(f"{ttype}: entrance complete must leave overlay clip none, got {neutral['vp']!r}")
            if neutral["vi"] not in ("", "none"):
                failures.append(f"{ttype}: entrance complete must leave overlay image none, got {neutral['vi']!r}")
            if neutral["vc"] not in ("", ""):
                failures.append(f"{ttype}: entrance complete must clear overlay background-size, got {neutral['vc']!r}")
            # determinism: same inputs -> same snapshot
            page.evaluate("([cfg]) => window.__rkTransition(cfg, cfg, 0.5, 0)", [cfg])
            if snaps[2] != page.evaluate(SNAP_JS):
                failures.append(f"{ttype}: transition styling is not deterministic")

        # ---- 4. per-scene transitions through __rkTransition ------------------
        cfg_in = {"type": "whip", "duration": 0.4, "color": "#000", "color2": "",
                  "dir": "left", "ease": "outExpo", "easeOut": "inQuad", "soft": 0.5, "amount": 0.5}
        cfg_out = {"type": "doors", "duration": 0.4, "color": "#041830", "color2": "",
                   "dir": "left", "ease": "inOutQuad", "easeOut": "inOutQuad", "soft": 0.5, "amount": 0.5}
        n_frames = timings[0].frames
        # entrance: whip transform must be active on frame 3
        pin, _ = transition_params_resolved(cfg_in, cfg_out, n_frames, 3, 60)
        page.evaluate("([c1, c2, pin]) => window.__rkTransition(c1, c2, pin, 0)", [cfg_in, cfg_out, pin])
        scene_t = page.evaluate("document.getElementById('rk-scene').style.transform")
        if "translateX" not in scene_t:
            failures.append(f"whip entrance should translate the scene, got {scene_t!r}")
        # neutral middle: exact identity
        page.evaluate("([c1, c2]) => window.__rkTransition(c1, c2, 1, 0)", [cfg_in, cfg_out])
        scene_t = page.evaluate("document.getElementById('rk-scene').style.transform")
        if scene_t not in ("", "none"):
            failures.append(f"neutral frames must leave no transform, got {scene_t!r}")
        # exit: doors paint two shrinking color panels (the NEXT scene's look)
        _, pout = transition_params_resolved(cfg_in, cfg_out, n_frames, n_frames - 3, 60)
        page.evaluate("([c1, c2, pout]) => window.__rkTransition(c1, c2, 1, pout)", [cfg_in, cfg_out, pout])
        ov_img = page.evaluate("document.getElementById('rk-transition').style.backgroundImage")
        ov_size = page.evaluate("document.getElementById('rk-transition').style.backgroundSize")
        ov_op = page.evaluate("document.getElementById('rk-transition').style.opacity")
        if "linear-gradient" not in ov_img or "% 100%" not in ov_size or ov_op == "0":
            failures.append(f"doors exit panels: img={ov_img!r} size={ov_size!r} opacity={ov_op!r}")

        # ---- JS errors ------------------------------------------------------
        if errors:
            failures.append(f"page errors: {errors[:3]}")
        browser.close()

    # ---- resolved per-scene plan sanity (pure python, no browser) ----------
    plan = {
        "id": "v7-probe-plan", "title": "plan", "voice": {"provider": "none"},
        "scenes": [
            {"id": "a", "duration": 1},
            {"id": "b", "duration": 1, "transition": {"type": "auto"}},
        ],
    }
    resolved = resolve_scene_transitions(load_project(plan))
    if resolved[0]["out"]["type"] != resolved[1]["in"]["type"]:
        failures.append("scene a's exit must equal scene b's entrance (auto resolves once)")

    if failures:
        print("PROBE FAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print("v7 browser probe: all green")
    print(f"  sentence layer: 4 sentences, hooks {[0,1,2,3]}, --rk-sentence ok")
    print(f"  beatSwap: panels swap per sentence with crossfade")
    print(f"  transition library: {len(TRANSITION_TYPES)} types deterministic + neutral-safe")
    print("  per-scene transitions: whip in / doors out verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
