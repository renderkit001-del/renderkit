"""v8.1: upgrade examples/boy-home-vs-gym.json with full motion design.

Surgical patch (in-depth, no prebuilt anything):
- every scene gets a declarative scene.motion plan: a DIFFERENT camera
  personality per scene (hook cross-pan / home warm push / gym tense push-in
  with shake / payoff pull-back reveal), mood-matched particles, kinetic
  hint typography and panel choreography
- the figure loops get animation-quality upgrades: anticipation/overshoot
  curls (outBack up, inQuad down = gravity), breathing chest/spine noise,
  head look sway, chin tuck under load, dumbbell micro-wobble, laptop flicker
- the hint titles restyle bold for kinetic typography
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
EX = ROOT / "examples" / "boy-home-vs-gym.json"

HINT_CSS = (
    "#stage{position:absolute;inset:0;overflow:hidden}#stage svg{position:absolute;inset:0}"
    ".hint{position:absolute;top:64px;left:72px;font:900 44px/1.05 'Arial Black',"
    "system-ui,sans-serif;color:#fff;letter-spacing:.05em;text-transform:uppercase;"
    "text-shadow:0 6px 32px rgba(0,0,0,.5)}"
)

MOTION = {
    "hook": {
        "life": "off",
        "camera": {
            "dolly": {"from": [-52, 4], "to": [52, -4], "dur": 4.8, "ease": "inOutSine"},
            "zoom": {"from": 1.12, "to": 1.07, "dur": 4.8, "ease": "inOutSine"},
            "drift": {"amp": 5, "speed": 0.05},
            "shake": {"amp": 0.5, "speed": 1.8},
        },
        "elements": [
            {"select": "#panel-l", "enter": {"from": {"x": -150, "opacity": 0, "blur": 10}, "dur": 0.95, "delay": 0.05, "ease": "outExpo"}},
            {"select": "#panel-r", "enter": {"from": {"x": 150, "opacity": 0, "blur": 10}, "dur": 0.95, "delay": 0.3, "ease": "outExpo"}},
            {"select": ".hint", "react": {"on": "word", "prop": "scale", "amp": 0.025}},
        ],
        "text": [{"select": ".hint", "units": "word", "effect": "flip", "dur": 0.6, "stagger": 0.13}],
        "particles": [{"kind": "dust", "count": 34, "z": 3}],
    },
    "home": {
        "life": "off",
        "camera": {
            "zoom": {"from": 1.1, "to": 1.02, "dur": 4.4, "ease": "inOutSine"},
            "drift": {"amp": 7, "speed": 0.05},
        },
        "elements": [
            {"select": "#stage > svg", "enter": {"from": {"scale": 1.05, "opacity": 0, "blur": 9}, "dur": 1.0, "ease": "outCubic"}},
        ],
        "text": [{"select": ".hint", "units": "word", "effect": "blur", "dur": 0.6, "stagger": 0.1}],
        "particles": [{"kind": "dust", "count": 30, "hue": [28, 48], "z": 3}],
    },
    "gym": {
        "life": "off",
        "camera": {
            "zoom": {"from": 1.04, "to": 1.09, "dur": 5.0, "ease": "inOutQuad"},
            "shake": {"amp": 1.15, "speed": 2.6},
            "drift": {"amp": 4, "speed": 0.07},
        },
        "elements": [
            {"select": "#stage > svg", "enter": {"from": {"scale": 1.06, "opacity": 0}, "dur": 0.8, "ease": "outCubic"}},
            {"select": ".hint", "react": {"on": "word", "prop": "y", "amp": 0.02}},
        ],
        "text": [{"select": ".hint", "units": "char", "effect": "rise", "dur": 0.5, "stagger": 0.045, "start": 0.2}],
        "particles": [{"kind": "dust", "count": 26, "hue": 210, "alpha": [0.06, 0.2], "z": 3}],
    },
    "payoff": {
        "life": "off",
        "camera": {
            "zoom": {"from": 1.18, "to": 1.03, "dur": 4.4, "ease": "outCubic"},
            "rotate": {"from": 1.5, "to": 0, "dur": 3.0, "ease": "outCubic"},
            "drift": {"amp": 5, "speed": 0.04},
        },
        "elements": [
            {"select": "#panel-l", "enter": {"from": {"x": -120, "opacity": 0, "blur": 8}, "dur": 0.8, "delay": 0.05, "ease": "outExpo"}},
            {"select": "#panel-r", "enter": {"from": {"x": 120, "opacity": 0, "blur": 8}, "dur": 0.8, "delay": 0.22, "ease": "outExpo"}},
        ],
        "text": [{"select": ".hint", "units": "char", "effect": "flip", "dur": 0.55, "stagger": 0.05}],
        "particles": [
            {"kind": "confetti", "count": 110, "size": [22, 46], "vel": [[-42, 42], [52, 96]], "alpha": [0.9, 1], "drift": 32, "spin": 300, "z": 4},
        ],
    },
}


def patch_js(js: str, scene_id: str) -> tuple[str, list[str]]:
    """Upgrade the figure animation quality. Returns (js, applied_patches)."""
    applied = []

    def sub(pattern, repl, count=1, label=""):
        nonlocal js
        new, n = re.subn(pattern, repl, js, count=count, flags=re.DOTALL)
        if n:
            js = new
            applied.append(label or pattern[:48])
        return n

    # 1) curls with anticipation + overshoot: up outBack (whip past), down
    #    inQuad (gravity) - replaces the flat sine on both curl loops.
    sub(
        r"const p = \(rk\.t % 2\.2\) / 2\.2;\s*\n\s*const lift = Math\.sin\(p \* Math\.PI\);[^\n]*",
        "const p = (rk.t % 2.4) / 2.4;\n"
        "    const lift = p < .42 ? rk.ease('outBack', p / .42) : 1 - rk.ease('inQuad', (p - .42) / .58);",
        label="gym curl anticipation",
    )
    sub(
        r"const pp = \(rk\.t % 2\.0\) / 2\.0;\s*\n\s*const lift = Math\.sin\(pp \* Math\.PI\);",
        "const pp = (rk.t % 2.2) / 2.2;\n"
        "    const lift = pp < .42 ? rk.ease('outBack', pp / .42) : 1 - rk.ease('inQuad', (pp - .42) / .58);",
        label="hook curl anticipation",
    )
    # 2) breathing + chin tuck on the gym brace
    sub(
        r"spine: 2 - lift \* 3, chest: -2 \+ lift \* 2,[^\n]*\n\s*head: 2,",
        "spine: 2 - lift * 3 + rk.noise(rk.t * .9, 21) * 1.2,\n"
        "      chest: -2 + lift * 2 + Math.sin(rk.t * 1.4) * 1.1,   // brace + breathe under load\n"
        "      head: 2 - lift * 2.5 + rk.noise(rk.t * .6, 7) * 2,   // chin tuck, eyes steady",
        label="gym breathing",
    )
    # 3) dumbbell micro-wobble under load
    sub(
        r"const hx = m\.handR\.tx, hy = m\.handR\.ty;",
        "const wob = Math.sin(rk.t * 16) * lift * 1.4;   // iron never sits perfectly still\n"
        "    const hx = m.handR.tx + wob, hy = m.handR.ty;",
        label="dumbbell wobble",
    )
    # 4) home: breathing spine + natural look sway
    sub(
        r"spine: 4, chest: -3,\s*\n\s*head: 5 \+ Math\.sin\(rk\.t \* 1\.3\) \* 2,[^\n]*",
        "spine: 4 + rk.noise(rk.t * .5, 3) * 1.5, chest: -3 + Math.sin(rk.t * 1.15) * 1.3,\n"
        "      head: 5 + Math.sin(rk.t * 1.3) * 2 + rk.noise(rk.t * .35, 11) * 4,   // eyes drift off-screen and back",
        label="home breathing + look sway",
    )
    # 5) laptop flicker while typing
    sub(
        r"const lit = 0\.75 \+ rk\.audio\.level\(rk\.t\) \* 0\.25;",
        "const lit = 0.75 + rk.audio.level(rk.t) * 0.25 + Math.sin(rk.t * 13.7) * 0.03;",
        label="laptop flicker",
    )
    # 6) panel ids for choreography (hook/payoff split scenes)
    sub(
        r"(sRight\.root\.setAttribute\('style', 'position:absolute;left:960px;top:0;width:960px;height:1080px'\);)",
        r"\1\n  sLeft.root.id = 'panel-l'; sRight.root.id = 'panel-r';",
        label="panel ids",
    )
    return js, applied


def main() -> int:
    data = json.loads(EX.read_text(encoding="utf-8"))
    for scene in data["scenes"]:
        sid = scene["id"]
        scene["css"] = HINT_CSS
        scene["js"], applied = patch_js(scene["js"], sid)
        scene["motion"] = MOTION[sid]
        print(f"{sid}: motion plan set, js patches: {applied or 'already upgraded'}")
    from renderkit.spec import load_project
    from renderkit.motion import motion_summary

    p = load_project(data)
    msum = motion_summary(p)
    print("schema OK -", {k: v for k, v in msum.items() if not isinstance(v, (list, dict))})
    EX.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {EX}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
