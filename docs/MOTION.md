# MOTION — the v8.1 motion-design layer + the v9.5 ambient depth floor

> A scene that does not move is a photo. v8.1 puts a motion director in the
> engine: a parametric camera, element choreography, kinetic typography,
> deterministic particles, depth parallax and a life floor that guarantees no
> frame ever sits frozen. **Motion tools, not motion looks** — every value is
> a parameter the agent sets, in the same spirit as rk.vec and rk.human.
>
> This is the deep fix for "animations look cheap": it upgrades **all**
> videos, not the ones where the agent happens to write good per-frame code.
>
> v9.5 adds the **ambient depth floor** (`scene.motion.depth`, default
> `auto`): a mood-reactive key-light bloom, two parallax bokeh orbs, a
> top-light wash, an edge vignette and fine film grain layered under and
> over every scene — the deep fix for "the backgrounds are flat". The
> lighting follows the 28-emotion layer (the frame cools when the script
> turns tense, warms when it turns proud) and the audio envelope (the
> bloom pulses with the voice). `depth: "off"` removes it entirely —
> the agent always owns the frame.

## The depth floor in one line

```json
"motion": {
  "depth": "auto",     // auto (default) | subtle | rich | off — cinematic
                       // lighting for every scene, mood-reactive, free
  "camera": {...}, "elements": [...], ...
}
```

## The two ways to direct motion

### 1. The declarative plan — `scene.motion` (preferred)

The engine executes the plan every frame. No per-frame JS, no timing math.

```json
{
  "id": "hook",
  "narration": "Same boy. Two rooms...",
  "html": "<div id='stage'>...</div><div class='hint'>HOME | GYM</div>",
  "css": ".hint{position:absolute;top:64px;left:72px;font:900 44px 'Arial Black',sans-serif}",
  "js": "...draw with rk.vec / rk.human as usual...",
  "motion": {
    "life": "off",
    "camera": {
      "dolly": {"from": [-52, 4], "to": [52, -4], "dur": 4.8, "ease": "inOutSine"},
      "zoom": {"from": 1.12, "to": 1.07, "dur": 4.8, "ease": "inOutSine"},
      "drift": {"amp": 5, "speed": 0.05},
      "shake": {"amp": 0.5, "speed": 1.8}
    },
    "elements": [
      {"select": "#panel-l", "enter": {"from": {"x": -150, "opacity": 0, "blur": 10}, "dur": 0.95, "delay": 0.05, "ease": "outExpo"}},
      {"select": ".hint", "react": {"on": "word", "prop": "scale", "amp": 0.025}}
    ],
    "text":   [{"select": ".hint", "units": "word", "effect": "flip", "dur": 0.6, "stagger": 0.13}],
    "particles": [{"kind": "dust", "count": 34, "z": 3}],
    "parallax":  [{"select": ".bg-far", "depth": 0.3}]
  }
}
```

### 2. The imperative API — `rk.motion` from scene js

Same engine, register-and-forget (call once at the top of the scene js; the
frame driver applies everything):

```js
rk.motion.cam({zoom: {from: 1.12, to: 1.0, dur: 2.5, ease: 'outCubic'}});
rk.motion.stagger('.stat', {enter: {from: {y: 64, opacity: 0}, dur: 0.7, stagger: 0.09, order: 'random'}});
rk.motion.text('#title', {units: 'word', effect: 'blur', stagger: 0.06});
rk.motion.particles(null, {kind: 'sparks', count: 60});
rk.motion.parallax('.bg', 0.4);
rk.motion.el('#logo', {enter: {from: {scale: 0.4, rot: -14}, spring: {frequency: 1.6, damping: 0.5}}});
rk.motion.clear();   // drop everything
rk.motion.noFloor(); // block the life floor explicitly
```

Diagnostics: `window.__rkMotionDiag()` → `{items, cam, floor, kinds, camState}`.

## The camera

| param | value forms | meaning |
|---|---|---|
| `dolly` | `[x, y]` · `{x, y}` · `[[t,[x,y]], ...]` · `{from, to, dur, ease}` | pan/track offset in px (the camera moves, the frame compensates) |
| `zoom` | number · track · `{from, to, dur, ease}` | 1 = neutral, >1 pushes in |
| `rotate` | number · track · `{from, to, dur, ease}` | degrees of roll |
| `drift` | `{amp, speed, zoom}` | organic fbm wander — the "alive camera" |
| `shake` | `{amp, speed, rot}` | handheld micro-shake |
| `ease` | ease name | default ease for this camera's tracks |
| `seed` | number \| string | different drift/noise personality |

The camera transforms `#rk-cam`, a wrapper the engine builds around the
scene content, so **authored transitions keep full control of `#rk-scene`**
and the two never fight. In scene CSS avoid `#rk-scene > *` selectors (the
children move into `#rk-cam`); target your own ids/classes.

Live camera state is mirrored to CSS vars `--rk-cam-x` / `--rk-cam-y` /
`--rk-cam-zoom`, so plain CSS can follow the camera.

**Overscan rule:** dolly moves expose stage edges when zoom is 1. Keep
`zoom >= 1 + (move_px / stage_size)` (or design content ~5% larger). The life
floor is overscan-safe by construction.

## Element choreography (`elements` / `rk.motion.el`)

```json
{
  "select": ".card",
  "enter": {"from": {"y": 90, "scale": 0.9, "opacity": 0, "blur": 6},
            "dur": 0.8, "delay": 0.1, "stagger": 0.14,
            "order": "center", "ease": "outExpo"},
  "exit":  {"to": {"y": -80, "opacity": 0}, "at": 3.4, "dur": 0.5, "ease": "inQuad"},
  "idle":  {"bob": {"amp": 6, "speed": 0.8}, "breathe": {"amp": 0.015, "speed": 0.35}},
  "react": {"on": "word", "prop": "scale", "amp": 0.05, "frequency": 2.4, "damping": 0.4},
  "origin": "50% 50%", "z": 3
}
```

- `enter.from` keys: `x, y, scale, rot, skew, opacity, blur` (px / deg /
  0..1). `enter.ease` **or** `enter.spring {frequency, damping}` for
  overshoot physics.
- `order`: `linear` · `center` (center-out) · `edges` · `random` (seeded) ·
  `reverse` — the wave direction across the selection.
- `react.on`: `word` or `cue` — a spring pulse on **every spoken word/cue**
  (dip → overshoot → settle). This is the narration lock with zero timing
  math: figures, logos, graphs pop as the script speaks them.
- `exit.at` is required (seconds); elements walk off before the cut.
- Motion owns `transform/opacity/filter/zIndex` on matched elements — don't
  hand-write those properties on the same nodes.

## Kinetic typography (`text` / `rk.motion.text`)

```json
{"select": "h1", "units": "word", "effect": "flip", "dur": 0.55,
 "stagger": 0.06, "start": 0.2,
 "from": {"y": 1.2}, "idle": {"wave": {"amp": 5, "speed": 2.0, "phase": 0.5}}}
```

- `units`: `word` | `char`; `effect` starting poses: `rise` · `slide` ·
  `flip` · `blur` · `scale` · `mask` — all fully overridable via `from`
  (`x`, `y` in em; `rx`, `scale`, `blurFs`, `opacity`, `clip`, `ease`).
- Revealed units can keep breathing with `idle.wave`.
- The element's text is split into `span.rk-u` (inline-block); the original
  string is preserved as `aria-label`. Plain-text elements only.
- Per-unit timings are absolute seconds, so reveals can straddle sentences.

## Particles (`particles` / `rk.motion.particles`)

A kind is just a starting param set — everything overridable:

| kind | feel | defaults |
|---|---|---|
| `dust` | ambient calm | slow rise, soft glow, emotion hue |
| `embers` | heat/energy | fast rise, warm hue, additive glow |
| `snow` | cold/quiet | fall + sway, source-over |
| `confetti` | payoff/celebration | falling rotating rects, rainbow |
| `bokeh` | cinematic depth | huge soft circles, very slow |
| `sparks` | reveals/impact | radial streaks from centre, fade with range |

Params: `count, hue` (number · `[from,to]` · `'emo'` · `'rainbow'`),
`size: [min,max]`, `vel: [[vx0,vx1],[vy0,vy1]]`, `alpha: [min,max]`,
`drift` (fbm wind), `shape: dot|soft|rect|streak`, `blend: lighter|source-over`,
`z`, `mount` (selector; default scene root), `seed`.

**Deterministic:** every particle's position is an analytic function of
`(t, seed, params)` — seeking backwards replays the frame exactly; two
renders are byte-identical. One field per scene reads best (20-60 count).

## Parallax (`parallax` / `rk.motion.parallax`)

`{"select": ".layer", "depth": 0.6}` — depth `0` is pinned to the frame,
`1` rides the camera exactly, `>1` overshoots it (foreground moves *faster*
than the camera = instant 2.5D), negative inverts. The engine composes
`translate · rotate · scale` from the live camera state, so one camera move
animates the whole depth stack.

## The life floor — `scene.motion.life`

The engine's guarantee that **no video ever looks frozen**:

- `auto` (default): if a scene has **no** motion plan, **no** rk.motion calls
  and no animating js, the engine adds a subtle, emotion-aware camera drift
  (slow fbm wander + micro push-in, overscan-safe) and a soft dust field
  scaled by `rk.emotion.energy`. Graphic captures (thumbnails/banners/logos)
  are excluded — a social image must be exactly what was authored.
- Author **anything** (plan or js) and the floor steps away — the agent owns
  every pixel of motion.
- `subtle` / `normal` / `rich` force the floor explicitly (0.5x / 1x / 1.7x);
  `off` opts out entirely (lint will flag a truly frozen scene).

## Determinism & performance

Everything in the motion layer is a pure function of `(t, params, seeds)`:
keyframe tracks, analytic springs, seeded rng/noise, wrapped analytic
particle paths. No state accumulates between frames; re-seeking a frame
reproduces it bit-for-bit. Cost per frame: one transform string per camera/
element, one canvas clear + N draws per particle field — measured within the
existing per-frame budget even on Actions runners (the 60fps cap and chunk
parallelism are unchanged).

## Where it runs

The same runtime is injected into **video stages and graphic stages**
(thumbnails, banners, logos, carousels): graphic frames can set
`capture_time` and use the motion system for composed captures (the life
floor never touches graphics).

## Learn more

- `renderkit_motion_guide` MCP tool — full param tables + worked plans.
- `examples/motion-showcase.json` — four scenes, four disciplines.
- `examples/boy-home-vs-gym.json` — the draw-it example with per-scene
  camera personalities, kinetic hints and word-reacting figures.
