"""Build examples/motion-showcase.json - the v8.1 motion-design showcase.

Four scenes, four motion disciplines, every one authored through the new
declarative scene.motion plan (zero per-frame JS for the motion itself):
1. camera     - parallax skyline dolly, depth layers, bokeh
2. type       - kinetic typography: char flip + word blur + wave idle
3. stagger    - stat deck: center-out spring cascade + word pops
4. payoff     - logo spring, confetti, camera pull-back settle

The visuals stay code-drawn (rk.vec/rk.human philosophy) and the narration
rides the sentence sync. This is the example an agent copies to see the full
motion surface at once.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

CSS = """
#stage{position:absolute;inset:0;overflow:hidden;font-family:'Arial Black',system-ui,sans-serif}
.word-line{position:absolute;left:60px;right:60px;top:44%;text-align:center;
  font:900 98px/1.06 'Arial Black',system-ui,sans-serif;color:#fff;
  letter-spacing:-.01em;text-shadow:0 10px 60px rgba(0,0,0,.55)}
.sub{position:absolute;left:0;right:0;top:63%;text-align:center;
  font:700 30px/1.3 Arial,system-ui,sans-serif;color:rgba(255,255,255,.72);
  letter-spacing:.22em;text-transform:uppercase}
.card{position:absolute;width:400px;height:250px;border-radius:22px;
  background:linear-gradient(160deg,hsl(var(--rk-shue) 62% 22%),hsl(var(--rk-shue) 70% 12%));
  border:1px solid hsl(var(--rk-shue) 60% 45%/.4);box-shadow:0 24px 70px rgba(0,0,0,.45);
  display:flex;flex-direction:column;justify-content:center;align-items:center;gap:14px}
.card .num{font:900 84px/1 'Arial Black',system-ui;color:hsl(var(--rk-shue) 90% 78%)}
.card .lab{font:700 22px/1 Arial,system-ui;color:rgba(255,255,255,.82);letter-spacing:.18em;text-transform:uppercase}
.bgword{position:absolute;top:24%;left:50%;transform:translateX(-50%);
  font:900 210px/1 'Arial Black',system-ui;color:hsl(var(--rk-shue) 60% 20%/.55)}
"""

SCENE_1_HTML = "<div id='stage'></div><div class='bgword'>DEPTH</div><div class='sub'>the camera never sleeps</div>"
SCENE_1_JS = """
(() => {
  // three depth planes of a night skyline, all code-drawn
  const mk = (sel, seed, top, tone, w) => {
    const s = rk.vec.svg(sel, {w: 1920, h: 1080});
    const r = rk.rng(seed);
    for (let x = -80; x < 2000; x += 90 + r() * 130) {
      const bw = 70 + r() * (w || 90), bh = 120 + r() * (top || 420);
      rk.vec.add(s.g('bg'), rk.vec.roundRect(x, 900 - bh, bw, bh + 200, 6), {fill: tone});
      // lit windows, deterministic
      for (let wy = 900 - bh + 24; wy < 880; wy += 34) {
        if (r() < .5) rk.vec.add(s.g('bg'), rk.vec.roundRect(x + 12 + r() * (bw - 30), wy, 12, 16, 3),
          {fill: 'hsl(45 90% 65% / ' + (.15 + r() * .5) + ')'});
      }
    }
    return s;
  };
  mk('#far', 11, 300, '#0e1626', 70).root.style.opacity = '.55';
  mk('#mid', 23, 460, '#152238', 95).root.style.opacity = '.8';
  const hero = rk.vec.svg('#hero', {w: 1920, h: 1080});
  // hero tower with a blinking beacon
  rk.vec.add(hero.g('bg'), rk.vec.roundRect(1560, 380, 210, 700, 10), {fill: '#1d2b45'});
  rk.vec.add(hero.g('bg'), rk.vec.roundRect(1668, 320, 16, 70, 8), {fill: '#f43f5e', id: 'beacon'});
  const strip = hero.g('live');
  const loop = () => {
    strip.innerHTML = '';
    rk.vec.add(strip, rk.vec.roundRect(1600, 430, 44, 30, 6), {fill: 'hsl(45 90% 70%)', op: .5 + .5 * (Math.sin(rk.t * 2.4) > .2 ? 1 : 0)});
  };
  loop(); requestAnimationFrame(() => { loop(); requestAnimationFrame(function cb() { loop(); requestAnimationFrame(cb); }); });
})();
"""
SCENE_1_HTML_FULL = (
    "<div id='stage'><div id='far' style='position:absolute;inset:0'></div>"
    "<div id='mid' style='position:absolute;inset:0'></div>"
    "<div id='hero' style='position:absolute;inset:0'></div></div>"
    "<div class='bgword'>DEPTH</div><div class='sub'>the camera never sleeps</div>"
)
# hero plane needs its own mount INSIDE #stage; far/mid as siblings of hero
SCENE_1_MOTION = {
    "life": "off",
    "camera": {
        "dolly": {"from": [-70, 6], "to": [70, -6], "dur": 4.6, "ease": "inOutSine"},
        "zoom": 1.1,
        "drift": {"amp": 4, "speed": 0.05},
    },
    "parallax": [
        {"select": "#far", "depth": 0.3},
        {"select": "#mid", "depth": 0.65},
        {"select": "#hero", "depth": 1.2},
    ],
    "elements": [{"select": ".sub", "enter": {"from": {"y": 40, "opacity": 0}, "dur": 0.7, "delay": 0.5, "ease": "outCubic"}}],
    "text": [{"select": ".bgword", "units": "char", "effect": "scale", "dur": 0.6, "stagger": 0.05, "start": 0.15, "idle": {"wave": {"amp": 6, "speed": 1.6, "phase": 0.5}}}],
    "particles": [{"kind": "bokeh", "count": 18, "z": 1}],
}

SCENE_2_HTML = "<div id='stage'></div><div class='word-line' id='big'>MOTION IS THE MESSAGE</div><div class='sub'>every word lands</div>"
SCENE_2_JS = """
(() => {
  // the background IS the sentence mood: a huge slow-breathing radial glow
  // tinted by the live emotion hue, drawn fresh each frame
  const stage = document.querySelector('#stage');
  const s = rk.vec.svg(null, {w: 1920, h: 1080});
  stage.appendChild(s.root);
  s.root.setAttribute('style', 'position:absolute;inset:0');
  const glow = rk.vec.gradRadial(s, 'g', [[0, 'hsl(var(--rk-emo-hue) 80% 55% / .34)'], [1, 'hsl(var(--rk-emo-hue) 70% 8% / 0)']]);
  const fg = s.g('live');
  const loop = () => {
    fg.innerHTML = '';
    const breathe = 560 + Math.sin(rk.t * 0.8) * 60 + rk.emotion.energy * 60;
    rk.vec.add(fg, rk.vec.ellipse(960, 540, breathe, breathe), {fill: glow});
    rk.vec.add(fg, rk.vec.ellipse(300 + Math.sin(rk.t * .5) * 40, 220, 220, 220), {fill: glow, op: .5});
    rk.vec.add(fg, rk.vec.ellipse(1620 - Math.cos(rk.t * .45) * 40, 860, 260, 260), {fill: glow, op: .4});
  };
  loop(); requestAnimationFrame(function cb() { loop(); requestAnimationFrame(cb); });
})();
"""
SCENE_2_MOTION = {
    "life": "off",
    "camera": {"zoom": {"from": 1.16, "to": 1.0, "dur": 4.2, "ease": "outCubic"}, "drift": {"amp": 6, "speed": 0.06}},
    "text": [
        {"select": "#big", "units": "char", "effect": "flip", "dur": 0.55, "stagger": 0.035, "idle": {"wave": {"amp": 5, "speed": 2.0, "phase": 0.45}}},
        {"select": ".sub", "units": "word", "effect": "blur", "dur": 0.6, "stagger": 0.08, "start": 0.7},
    ],
    "elements": [{"select": "#big", "react": {"on": "word", "prop": "scale", "amp": 0.02}}],
    "particles": [{"kind": "sparks", "count": 30, "z": 1}],
}

SCENE_3_HTML = (
    "<div id='stage'></div>"
    "<div class='card' style='left:210px;top:120px'><div class='num'>1.03x</div><div class='lab'>push</div></div>"
    "<div class='card' style='right:210px;top:120px'><div class='num'>60</div><div class='lab'>fps</div></div>"
    "<div class='card' style='left:210px;bottom:150px'><div class='num'>28</div><div class='lab'>emotions</div></div>"
    "<div class='card' style='right:210px;bottom:150px'><div class='num'>100</div><div class='lab'>batch</div></div>"
    "<div class='sub' style='top:52%'>choreography, not slides</div>"
)
SCENE_3_JS = """
(() => {
  // thin ambient grid so the cascade has a floor to land on
  const stage = document.querySelector('#stage');
  const s = rk.vec.svg(null, {w: 1920, h: 1080});
  stage.appendChild(s.root);
  s.root.setAttribute('style', 'position:absolute;inset:0');
  const g = s.g('bg');
  for (let x = 0; x <= 1920; x += 120) rk.vec.add(g, rk.vec.capsule(x, 0, x, 1080, 1), {fill: 'hsl(210 30% 60% / .07)'});
  for (let y = 0; y <= 1080; y += 120) rk.vec.add(g, rk.vec.capsule(0, y, 1920, y, 1), {fill: 'hsl(210 30% 60% / .07)'});
})();
"""
SCENE_3_MOTION = {
    "life": "off",
    "camera": {"zoom": {"from": 1.08, "to": 1.02, "dur": 4.0, "ease": "inOutSine"}, "shake": {"amp": 0.5, "speed": 1.4}},
    "elements": [
        {"select": ".card", "enter": {"from": {"y": 110, "scale": 0.86, "opacity": 0, "blur": 7}, "dur": 0.85, "stagger": 0.14, "order": "center", "ease": "outExpo", "spring": None} if False else {"from": {"y": 110, "scale": 0.86, "opacity": 0, "blur": 7}, "dur": 0.85, "stagger": 0.14, "order": "center", "ease": "outExpo"}},
        {"select": ".card .num", "react": {"on": "word", "prop": "scale", "amp": 0.05}},
    ],
    "text": [{"select": ".sub", "units": "word", "effect": "rise", "dur": 0.5, "stagger": 0.07, "start": 0.9}],
    "particles": [{"kind": "dust", "count": 24, "z": 1}],
}

SCENE_4_HTML = "<div id='stage'></div><div class='word-line' id='logo'>RENDERKIT</div><div class='sub' id='tag'>motion for every frame</div>"
SCENE_4_JS = """
(() => {
  // a clean radial bloom behind the logo, code-drawn
  const stage = document.querySelector('#stage');
  const s = rk.vec.svg(null, {w: 1920, h: 1080});
  stage.appendChild(s.root);
  s.root.setAttribute('style', 'position:absolute;inset:0');
  const bloom = rk.vec.gradRadial(s, 'b', [[0, 'hsl(200 90% 65% / .28)'], [1, 'hsl(200 90% 65% / 0)']]);
  const fg = s.g('live');
  const loop = () => {
    fg.innerHTML = '';
    const rr2 = 420 + Math.sin(rk.t * 1.1) * 18;
    rk.vec.add(fg, rk.vec.ellipse(960, 540, 760, 760), {fill: bloom});
    rk.vec.add(fg, rk.vec.ellipse(960, 540, rr2, rr2), {fill: 'none', stroke: 'hsl(45 90% 60% / .45)', lw: 4});
  };
  loop(); requestAnimationFrame(function cb() { loop(); requestAnimationFrame(cb); });
})();
"""
SCENE_4_MOTION = {
    "life": "off",
    "camera": {"zoom": {"from": 1.2, "to": 1.0, "dur": 3.8, "ease": "outCubic"}, "rotate": {"from": -1.4, "to": 0, "dur": 2.6, "ease": "outCubic"}},
    "elements": [
        {"select": "#logo", "enter": {"from": {"scale": 0.4, "rot": -14, "opacity": 0}, "dur": 1.0, "ease": "outExpo", "spring": {"frequency": 1.6, "damping": 0.5}}},
        {"select": "#tag", "enter": {"from": {"y": 36, "opacity": 0}, "dur": 0.6, "delay": 0.55, "ease": "outCubic"}},
    ],
    "text": [{"select": "#logo", "units": "char", "effect": "blur", "dur": 0.7, "stagger": 0.045}],
    "particles": [
        {"kind": "confetti", "count": 110, "size": [22, 46], "vel": [[-42, 42], [52, 96]], "alpha": [0.9, 1], "drift": 32, "spin": 300, "z": 3},
        {"kind": "bokeh", "count": 8, "alpha": [0.03, 0.06], "z": 1},
    ],
}

CAPTION_CSS = (
    "#rk-caption-layer{display:flex;align-items:flex-end;justify-content:center}"
    ".rk-line{font:700 42px/1.25 'Arial Black',system-ui,sans-serif;color:#fff;"
    "background:rgba(8,12,20,.42);padding:10px 22px;border-radius:14px;"
    "text-shadow:0 3px 18px rgba(0,0,0,.6)}"
    ".rk-w{margin:0 .12em}.rk-w.rk-active{color:hsl(45 95% 68%)}"
)

PROJECT = {
    "id": "motion-showcase",
    "title": "RenderKit v8.1 - The Motion Release",
    "description": "Four motion disciplines in one video: parallax camera, kinetic typography, spring-staggered choreography and a payoff with confetti. Every move is a declarative scene.motion plan - zero per-frame motion JS.",
    "tags": ["renderkit", "motion-design", "animation", "camera", "kinetic-type", "particles"],
    "voice": {"provider": "kokoro", "voice": "am_onyx", "speed": 0.98},
    "captions": {"enabled": True, "max_words": 7, "html": "{{words}}", "css": CAPTION_CSS},
    "music": {"source": "ai", "volume": 0.5, "fade_in": 1.2, "fade_out": 2.5},
    "sound": {"auto": True, "volume": 0.45},
    "data": {"claim": "motion design for every scene, not just one"},
    "transition": {
        "duration": 0.6,
        "html": "<div class='slash'></div>",
        "css": ".slash{position:absolute;left:-14%;top:-10%;bottom:-10%;width:24%;"
        "background:linear-gradient(100deg,transparent,rgba(255,255,255,.92),transparent);"
        "transform:translateX(calc((var(--rk-pin) + var(--rk-pout)) * 480%)) skewX(-8deg)}",
        "js": "window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => {"
        " ov.style.opacity = '1';"
        " const e = ctx.ease('inOutQuad', ctx.entering ? pin : pout);"
        " el.style.filter = 'brightness(' + (1 + .35 * (1 - e)) + ')'; }",
        "data": {},
    },
    "scenes": [
        {
            "id": "camera",
            "narration": "Watch the camera. A static frame is a photo. A moving frame is a movie, and it costs you zero lines of animation code.",
            "html": SCENE_1_HTML_FULL,
            "css": CSS,
            "js": SCENE_1_JS,
            "motion": SCENE_1_MOTION,
        },
        {
            "id": "type",
            "narration": "Typography can move like a cast of actors. Every character flips in, then the whole line breathes with the sentence.",
            "html": SCENE_2_HTML,
            "css": CSS,
            "js": SCENE_2_JS,
            "motion": SCENE_2_MOTION,
        },
        {
            "id": "stagger",
            "narration": "Choreograph groups, not slides. A center-out cascade with spring physics, and every stat pops on the spoken word.",
            "html": SCENE_3_HTML,
            "css": CSS,
            "js": SCENE_3_JS,
            "motion": SCENE_3_MOTION,
        },
        {
            "id": "payoff",
            "narration": "One plan per scene. Any agent, any niche, any client. That is motion design for every frame you will ever ship.",
            "html": SCENE_4_HTML,
            "css": CSS,
            "js": SCENE_4_JS,
            "motion": SCENE_4_MOTION,
        },
    ],
}


def main() -> int:
    # SCENE_3 hack above avoided: simplify the first element spec plainly
    PROJECT["scenes"][2]["motion"]["elements"][0] = {
        "select": ".card",
        "enter": {"from": {"y": 110, "scale": 0.86, "opacity": 0, "blur": 7}, "dur": 0.85, "stagger": 0.14, "order": "center", "ease": "outExpo"},
    }
    from renderkit.spec import load_project
    from renderkit.motion import motion_summary

    p = load_project(PROJECT)
    msum = motion_summary(p)
    out = ROOT / "examples" / "motion-showcase.json"
    out.write_text(json.dumps(PROJECT, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("schema OK -", {k: v for k, v in msum.items() if not isinstance(v, (list, dict))})
    # every scene js must parse
    import ast
    import subprocess
    import tempfile
    import os

    for s in PROJECT["scenes"]:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(s["js"])
            path = f.name
        r = subprocess.run(["node", "--check", path], capture_output=True, text=True)
        os.unlink(path)
        print(s["id"], "js", "OK" if r.returncode == 0 else f"FAIL {r.stderr[:160]}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
