# Transitions (v7)

Every scene boundary can look different. v7 ships a **40-type cinematic
library**, **per-scene overrides** and a deterministic **auto-variety mode**
on top of the v5 from-scratch `custom` transition — with zero creative
blockage: a project with no transition settings renders exactly like before.

## Where transitions live

```json
{
  "transition": { "type": "auto", "duration": 0.55 },
  "scenes": [
    { "id": "hook" },
    { "id": "beat", "transition": { "type": "whip", "dir": "left", "duration": 0.4 } },
    { "id": "payoff", "transition": { "type": "auto", "pool": ["cube", "doors", "page"] } }
  ],
  "sound": { "auto": true }
}
```

- **`project.transition`** — the default for every scene that does not set
  its own.
- **`scene.transition`** — the look of THIS scene's entrance; the previous
  scene's exit automatically uses it too (the incoming scene's transition is
  what carries the viewer across the boundary). With no per-scene overrides
  this is exactly the v5/v6 behaviour.
- **`type: "auto"`** — the engine picks a different cinematic transition for
  every boundary, deterministically seeded from the project id: the same
  project always renders the same, a 100-video batch varies boundary by
  boundary. `pool: [...]` narrows the draw.
- **`type: "custom"`** — fully agent-authored (HTML/CSS/JS, the
  `window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl)` hook and the
  `--rk-pin/--rk-pout` CSS vars). **Project-level only** — a stage page can
  host one custom hook, so the spec rejects `scene.transition.type ==
  "custom"` with a clear message.

## Parameters (all types)

| Field | Meaning |
| --- | --- |
| `duration` | Seconds, 0.1–2.0 (clamped to half the scene on both ends) |
| `dir` | Direction the motion moves toward on exit: `left/right/up/down`, `in/out`, or `auto` (deterministic pick) |
| `color` | Primary colour (dip base, wipe bar, door/blinds panels) |
| `color2` | Secondary tint (burn glow, leak light band) |
| `ease` / `easeOut` | RKFX easing names for entrance/exit (default per type) |
| `soft` | Edge feather 0–1 (wipe-soft, luma) |
| `amount` | Intensity 0–1 (glitch, shake, flash, strobe, burn) |

The engine feeds raw linear entrance/exit progress; the library applies the
per-type easing itself, so `pin` reaches 0 on the first frame, 1 when the
entrance is done, and an exit that fully covers (dip, doors, jam) meets the
next scene's entrance with **no one-frame pop**.

## The 40 built-ins

**Motion cuts** — `slide`, `push` (translate + settle scale), `whip`
(120% pan with motion blur), `lift` (vertical slide), `roll` (slide +
rotation), `swing` (outBack arc), `shake` (deterministic camera jolt +
scale punch), `tilt` (rotateX/Y with perspective), `flip` (3D Y flip),
`spin` (180° rotate + scale), `zoom` (in/out scale), `dolly` (fast push-in
with blur), `drop` (falls with outBounce), `rise`.

**Wipes and masks** — `wipe` (hard edge, 4 directions), `wipe-soft`
(feathered gradient edge), `jam` (two halves retract), `doors` (two door
panels), `blinds` (10 staggered rows), `venetian` (staggered columns),
`slice` (zig-zag diagonal stagger), `iris` (growing hole), `diamond`
(collapsing diamond), `luma` (light wipe from the corner + brightness
pulse), `ripple` (travelling sine-wave edge).

**Light and fx** — `flash` (decaying blink in, smooth peak out), `strobe`
(deterministic blink steps), `burn` (orange radial burn + sepia/saturate),
`leak` (warm light band sweeping through), `glitch` (stepped jitter + RGB
band overlay + hue-shift), `rgb` (chromatic edge split), `pixel`
(mosaic blur + contrast), `grain` (feTurbulence noise dissolve), `morph`
(blur + scale morph).

**3D turns** — `cube` (90° Y turn with perspective), `door` (hinged swing),
`page` (100° page turn with dimming), `card` (rotateX flip from the bottom
edge).

Plus the originals: `dip` (colour dip) and `fade`.

## Determinism

Every transition is a pure function of the eased entrance/exit progress —
no timers, no randomness, no state. The browser probe
(`scripts/v7_browser_probe.py`) verifies all 40 types are deterministic and
leave the scene at an exact identity once the entrance completes (no
leftover `scale(1)` compositing layer, no stray `perspective()` shadowing
3D content inside the scene).
