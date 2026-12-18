# Transitions (v9.5): two-scene composites, authored as code

v7 shipped a 40-type built-in library. **v8 deleted it** and made every
transition agent-authored code. **v9.5 SEAMLESS** fixed the last structural
seam: when the incoming scene's transition defines
`window.__rkBoundaryCustom`, the two scenes **overlap** and BOTH stay alive
through the boundary - the outgoing scene renders its final frames while
the incoming scene renders its first ones, and the agent's code composes
the two live layers. No dip plates, no hard page cut, no empty
mid-transition frames.

```
v5    custom (project-level only)
v6    custom + 5 primitives
v7    40 built-ins + auto variety   <- removed
v8    authored code, per scene, agent-owned timing
v9.5  __rkBoundaryCustom: two-scene LIVE composites (scenes overlap)
```

## The boundary composite (v9.5)

```js
window.__rkBoundaryCustom = (p, layerA, layerB, ov, ctx) => {
  // p:      0 -> 1 boundary progress (0 = outgoing scene alone, 1 = incoming)
  // layerA: the OUTGOING scene, still rendering live (its last frames)
  // layerB: the INCOMING scene, already rendering (its first frames)
  // ov:     the transition's own overlay (your html/css), above both layers
  const e = ctx.ease('inOutCubic', p);
  layerB.style.transform = 'translateY(' + ((1 - e) * 104) + '%)';  // push up
  layerA.style.filter = 'brightness(' + (1 - .35 * e) + ') blur(' + (e * 2) + 'px)';
};
```

Because both scenes are ALIVE in the same frame, real editorial moves
become one hook: pushes, wipes, zoom-throughs, whip pans, doors, 3D rolls,
parallax crosses, liquid rises, glitch slices, light sweeps - the incoming
scene keeps animating underneath whatever the outgoing one does. The
`duration` becomes the overlap length: the video plays the seam ONCE
instead of exit-overlay + hard cut + entrance-overlay.

`ctx` carries `p`, `ease`/`EASE`, `duration`, `fps`, `t`, `data`, and both
scenes' identities: `ctx.from = {id, hue}` / `ctx.to = {id, hue}` - so the
composite can tint toward the incoming mood, echo the outgoing palette,
anything.

Safety rails (all automatic):

- both layers are strict-reset to identity every frame before your hook
  runs - nothing leaks between frames or boundaries
- without the hook (or if it throws) the engine falls back to a plain
  crossfade of the two live layers - never a blank plate
- the boundary stage never captures a frame before both scene screenshots
  are decoded

`layerA`/`layerB` are full-screen divs holding the live scene frames as
images; style them with transforms, `clip-path`, `filter`, `opacity`,
`border-radius` - and read `layerA.querySelector('img').src` if your look
needs copies (doors, glitch slices) inside your overlay.

## The v8 per-scene overlay (unchanged, still supported)

Transitions without the boundary hook keep the exact v8 model - the
author's `__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx)` runs
inside each scene's own stage with the phase progress:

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
| `duration` | Boundary hook: the overlap length (0.08–2.0s, clamped to a third of both scenes). Overlay hook: seconds of motion per phase. **The agent owns the timing.** |
| `html` | Overlay content, injected full-screen above the layers/scene |
| `css` | Overlay styles. In the v8 model it may read `--rk-pin` / `--rk-pout`; in boundary stages it may read `--rk-p` |
| `js` | Boundary composites define `__rkBoundaryCustom`; overlay transitions define `__rkTransitionCustom` |
| `data` | Free-form params your hook reads via `ctx.data` |

At least one of `html` / `css` / `js` must be present - there are no
built-ins to fall back to, by design. Passing any v5-v7 `type`
(`"slide"`, `"auto"`, `"custom"`, ...) fails validation with a message that
explains exactly this.

## Per scene

`scene.transition` overrides `project.transition` for that boundary. The
boundary INTO scene N is driven by **scene N's own transition** (its
authored entrance), so every scene break carries its own look:

```json
"scenes": [
  {"id": "hook",     "transition": {"duration": 0.5, "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{...push...}"}},
  {"id": "proof",    "transition": {"duration": 0.44, "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{...zoom through...}"}},
  {"id": "cta",      "transition": {"duration": 0.6, "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{...iris bloom...}"}}
]
```

A scene with no transition on either side renders a **hard cut** - also a
choice, and respected.

## The v8 overlay runtime contract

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

## CSS-only transitions (v8 model)

The engine publishes `--rk-pin` / `--rk-pout` on `<html>` every boundary
frame, so an overlay transition can be pure CSS:

```json
{"duration": 0.55,
 "html": "<div class='wipewrap'></div>",
 "css": ".wipewrap{position:absolute;inset:0}.wipewrap::before{content:'';position:absolute;top:0;bottom:0;left:-12%;width:22%;background:linear-gradient(90deg,#f43f5e,#f59e0b);transform:translateX(calc((var(--rk-pin) + var(--rk-pout)) * 470%)) rotate(8deg)}"}
```

## Learn by mutation

The MCP tool **`renderkit_transition_guide()`** ships complete worked
transitions - v9.5 boundary composites (push, zoom-through, whip pan,
doors, diagonal wipe, glitch, iris bloom, parallax cross, liquid rise, 3D
roll, light sweep) plus the v8 overlay examples (luma sweep, shape cascade,
3D card turn, film burn, pure-CSS wipe) - each a full hook you can paste
and mutate. The `examples/*.json` files in this repo carry different
authored transitions per file.

There is no `type: "auto"`. For a 100-video batch, vary the transition by
**writing** variety: derive parameters from `ctx.data` + the project id and
let the model author each one - deterministic, endless, and yours.
