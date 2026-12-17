# Transitions (v8): every transition is code the agent authors

v7 shipped a 40-type built-in library. **v8 deleted it.** A preset library is
a creative ceiling: after a hundred videos every `glitch` looks like every
other glitch. The engine now ships **zero looks** - it ships the *contract*
below, and every boundary look is the agent's own JS/HTML/CSS, with the
agent's own timing.

```
v5    custom (project-level only)
v6    custom + 5 primitives
v7    40 built-ins + auto variety   <- removed
v8    authored code, per scene, agent-owned timing
```

## The spec

```json
{
  "transition": {
    "duration": 0.6,
    "html": "<div class='veil'></div>",
    "css": ".veil{position:absolute;inset:0;background:var(--v);opacity:calc(1 - var(--rk-pin))}",
    "js": "window.__rkTransitionCustom = (pin, pout, sceneEl, overlayEl, ctx) => { ... }",
    "data": {"v": "#ff7a1a"}
  }
}
```

| Field | Meaning |
| --- | --- |
| `duration` | Seconds of motion per phase (0.08–2.0, clamped to half the scene per side). **The agent owns the timing.** |
| `html` | Overlay content, injected full-screen above the scene (overlay starts transparent + hidden) |
| `css` | Overlay styles. May read the live `--rk-pin` / `--rk-pout` progress vars - zero-JS transitions work |
| `js` | The motion: define `window.__rkTransitionCustom`; the engine calls it on **every boundary frame** |
| `data` | Free-form params your hook reads via `ctx.data` (colours, shapes, stagger counts...) |

At least one of `html` / `css` / `js` must be present - there are no
built-ins to fall back to, by design. Passing any v5-v7 `type`
(`"slide"`, `"auto"`, `"custom"`, ...) fails validation with a message that
explains exactly this.

## Per scene

`scene.transition` overrides `project.transition` for that boundary (both
directions: this scene's entrance and the previous scene's exit). Give every
scene break its own authored look - that is the point:

```json
"scenes": [
  {"id": "hook",     "transition": {"duration": 0.7, "js": "...cascade..."}},
  {"id": "proof",    "transition": {"duration": 0.45, "js": "...glitch..."}},
  {"id": "cta",      "transition": {"duration": 0.8, "js": "...film burn..."}}
]
```

A scene with no transition on either side renders a **hard cut** - also a
choice, and respected.

## The runtime contract

```js
window.__rkTransitionCustom = (pin, pout, sceneEl, overlayEl, ctx) => {
  // pin:  0 -> 1 entrance progress (1 = entrance complete)
  // pout: 0 -> 1 exit progress (1 = final frame of the scene)
  // the hook runs on every boundary frame and once more with (1, 0)
  // after the boundary ends, then the engine resets everything.
};
```

`ctx` carries everything a transition needs:

| Key | Content |
| --- | --- |
| `pin` / `pout` | the same phase progress (0..1, linear) |
| `entering` | true during the entrance phase, false during the exit |
| `duration` | the phase's duration in seconds |
| `scene` | the scene id |
| `data` | the transition's own `data` object |
| `emotion` | the **live 28-emotion mood** at this moment: `{label, hue, energy, valence}` - colour your transition with `hsl(ctx.emotion.hue 70% 55%)` |
| `sentence` | the live `rk.sentence` object |
| `t` | current scene-local time |
| `ease` / `EASE` | `ctx.ease('outCubic', p)` + the raw table (quad/cubic/quart/expo/sine/back/elastic/bounce, in/out/inOut) |

Safety rails (all automatic):

- the overlay container is transparent and `z-index`-ed above the scene; your
  html/css is the only thing that appears
- when a boundary ends the engine resets `sceneEl` and the overlay to a
  strict identity (opacity/transform/filter/clip cleared) - nothing leaks
- without a js hook, authored html/css still fades through as a safety net

## CSS-only transitions

The engine publishes `--rk-pin` / `--rk-pout` on `<html>` every boundary
frame, so a transition can be pure CSS:

```json
{"duration": 0.55,
 "html": "<div class='wipewrap'></div>",
 "css": ".wipewrap{position:absolute;inset:0}.wipewrap::before{content:'';position:absolute;top:0;bottom:0;left:-12%;width:22%;background:linear-gradient(90deg,#f43f5e,#f59e0b);transform:translateX(calc((var(--rk-pin) + var(--rk-pout)) * 470%)) rotate(8deg)}"}
```

## Learn by mutation

The MCP tool **`renderkit_transition_guide()`** ships complete worked
transitions - luma sweep, shape cascade, glitch slice, 3D card turn, film
burn, pure-CSS wipe - each a full hook you can paste and mutate. The
`examples/*.json` files in this repo carry different authored transitions
per file; `examples/boy-home-vs-gym.json` uses four distinct ones in one
video.

There is no `type: "auto"`. For a 100-video batch, vary the transition by
**writing** variety: derive parameters from `ctx.data` + the project id and
let the model author each one - deterministic, endless, and yours.
