# Creative surface: what is possible

RenderKit has no templates or presets. The engine gives an agent a deterministic browser stage, a timing API and (v8) nine built-in creative layers: the **drawing kit (rk.vec + rk.human)**, **sentence sync**, **beat sync**, the **28-emotion mood layer**, **audio reactivity**, the **RKFX** motion library, **transitions as authored code**, **AI background music** and the **auto sound design**. Everything else is ordinary web code. Call the `renderkit_creative_catalog` and `renderkit_visual_cookbook` MCP tools for the same list with copy-paste snippets.

## Drawing kit (v8) - DRAW the script, don't type it

Text explains, art sells: a script about *"a boy at home vs the gym"* must
SHOW a boy, a room, a gym. `rk.vec` (SVG paths, capsules, noise-warped blobs,
gradients) and `rk.human` (a parametric posable figure) are injected into
every scene and make any noun drawable. Full recipes:
[VISUALS.md](VISUALS.md) + the `renderkit_visual_cookbook` MCP tool; the
flagship is `examples/boy-home-vs-gym.json`.

## Emotion layer (v8) - 28 moods, scored per sentence

The go_emotions model scores every sentence during prepare; `rk.emotion` +
`--rk-emo-hue` / `--rk-emo-energy` / `--rk-emo-valence` follow the script's
feelings in every scene, and the arc conditions the AI BGM. Details:
[EMOTION.md](EMOTION.md).

## Visuals (v5)

- **HTML/CSS** — any layout, typography, grid, glassmorphism, blend modes, masks, clip-path, gradients, filters. CSS animations are paused and seeked deterministically; CSS transitions are discouraged because they run on wall time.
- **SVG** — vector illustrations, animated paths, charts, diagrams, dataviz.
- **Canvas 2D / WebGL / WebGPU** — particles, shaders, 3D scenes, Three.js, PixiJS, D3, GSAP, anime.js, Lottie. Bundle any framework with `assets` (`{{asset:gsap.min.js}}`); the browser runs it.
- **Custom fonts** — bundle woff2/ttf files as assets and use `@font-face`.
- **Arbitrary data** — `project.data` and `scene.data` are available as `rk.project.data` / `rk.data`; drive charts, tickers, maps, code typography or simulations from JSON.
- **URL images** — `images: [{name, url}]` copies direct image URLs (or local files) into the bundle; use them as `{{img:name}}`. There is no AI image generation; demos are code-only and a prompt without a url renders a deterministic designed fallback.
- **Any aspect ratio** — 1920x1080, 1080x1920, square, or any even size up to 3840.

## Sentence sync (v7)

Caption cues never cross a sentence boundary, and the runtime exposes sentences as first-class events. The visual for sentence *i* stays until sentence *i+1* starts speaking — the picture cannot lag behind the script:

```js
const s = rk.sentence;   // {index, count, text, progress, first, last, hue, start, end, wordCount}
window.__rkSentenceHook = (i, s) => { swapTheLayout(i); };  // fires once per sentence
```

- CSS variables: `--rk-sentence`, `--rk-sentences`, `--rk-sp` (0..1 through the sentence), `--rk-shue` (a deterministic hue derived from the sentence text — recolour the whole stage per sentence with `hsl(var(--rk-shue) 70% 18%)`).
- **One visual per sentence with zero code:** `rk.beatSwap('#panels', {from:'random', to:'top'})` turns a container's children into per-sentence panels with deterministic enter/exit motion and a crossfade; silent scenes cycle the panels evenly. Pure HTML works too: `<div data-rk-swap="zoom">...</div>` auto-registers on the first frame.

```html
<div data-rk-swap='{"from":"random","to":"top"}'>
  <div>visual for sentence one</div>
  <div>visual for sentence two</div>
  <div>visual for sentence three</div>
</div>
```

## Beat sync (v6)

The engine knows exactly which cue and word is being spoken at every frame, so the picture always follows the script instead of showing "the previous sentence's visual":

```js
if (rk.beat.index !== lastBeat) {        // a new cue started
  lastBeat = rk.beat.index;
  panel.dataset.beat = rk.beat.index;   // swap the layout here
}
const p = rk.beat.progress;              // 0..1 through the cue
const w = rk.beat.wordProgress;          // 0..1 through the active word
```

- `rk.beat`: `index` (-1 between cues), `count`, `text`, `word`, `wordIndex`, `progress`, `wordProgress`.
- CSS variables updated every frame: `--rk-cue`, `--rk-beat`, `--rk-word`, `--rk-wordp` — layout changes and motion can be pure CSS.
- `window.__rkBeatHook = (cueIndex, beat) => {}` fires once per new cue (drop a card, fire a tick, change the accent colour).

## Transitions (v7)

40 cinematic built-ins (motion cuts, wipes/masks, light/fx, 3D turns), per-scene overrides, `type: 'auto'` deterministic per-boundary variety, and the fully from-scratch `custom` type. See [TRANSITIONS.md](TRANSITIONS.md).

## Audio reactivity (v6)

The mixed narration+SFX track is analysed in prepare into a 24-band envelope. Scenes read it live:

```js
const level = rk.audio.level(rk.t);     // loudness 0..1
const bands = rk.audio.bands(rk.t);    // 24 values 0..1, bass..high
glow.style.transform = `scale(${1 + bands[0] * 0.5})`;
```

CSS-only equivalents (also usable in caption and transition CSS): `--rk-a-level`, `--rk-a-bass`, `--rk-a-mid`, `--rk-a-high`. Rows are interpolated per frame, so motion glides; the analysis is deterministic (the same audio always yields the same envelope).

## RKFX (v6)

A creative library injected into every scene — no download, no framework, and everything is a pure function of time:

- **Easing** — `rk.easing` / `rk.ease(name, p)`: linear, quad/cubic/quart/expo/sine/back/elastic/bounce, in/out/inOut.
- **Keyframe tracks** — `rk.track([[0, 0], [0.5, 120], [1, 60]], t, 'outCubic')`; values may be numbers or arrays (x, y, z); per-segment eases via `['linear', 'outBack']`.
- **Springs** — `rk.spring(t, from, to, {frequency, damping})`: an analytic underdamped spring, pure function of time (no state, no drift).
- **Noise** — `rk.noise(x, seed)`, `rk.noise2(x, y, seed)`, `rk.fbm(x, octaves, seed)`, `rk.hash(i, j)`, `rk.rng(seed)()` — deterministic value noise, fractal noise and random streams for particles, grain and wobble.
- **Colour + math** — `rk.hsl`, `rk.lerpColor`, `rk.lerp`, `rk.clamp`, `rk.smoothstep`, `rk.map`.
- **3D math** — `rk.v3` (vec3) and `rk.mat4` (column-major, WebGL convention: `ident/mul/perspective/translate/rotX/rotY/rotZ/apply/project`). Project 3D points to pixels without WebGL: `rk.mat4.project([x, y, z], viewProj, width, height)` returns `{x, y, z, scale, visible}` — perfect for parallax layers, wireframes, orbiting labels and pseudo-3D scenes made of DOM/SVG elements.
- **Bone rigs (the first step into character animation)**:
  - 2D: `rk.rig2d([{id, parent, len, rest}], pose, t)` returns joints `{x, y, angle, tx, ty}`; draw with SVG/DOM and place segments with `rk.pose(el, joint)` (`transform-origin: 0 0`). `pose` values are numbers, keyframe tracks or `{track, ease}`.
  - 3D: `rk.rig3d([{id, parent, len, rest: [rx, ry, rz]}], pose, t)` returns `{mat, pos, tip, len0}` per bone; feed `mat` into `rk.mat4.project`, use them as camera-independent transforms, or hand them to Three.js bone matrices.
  - Cycles are guarded (they resolve instead of hanging), and rigs solve children from parents so a character is a few lines of data.

## Motion rules

- **`rk.t`** — scene-local time in seconds, updated every frame.
- **`rk.frame`** — exact frame number.
- **`requestAnimationFrame`** — driven by a virtual clock; rAF-based frameworks work deterministically.
- **Timers** — `setTimeout`/`setInterval` also follow the virtual clock.
- **CSS keyframes** — paused and seeked by `animation.currentTime`.
- **Transitions (v8)** — zero prebuilt looks. The transition overlay is your own HTML/CSS/JS per scene, driven by `--rk-pin`/`--rk-pout` or `window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx)` called every boundary frame. See [TRANSITIONS.md](TRANSITIONS.md) and `renderkit_transition_guide()`.
- **Captions** — custom HTML/CSS; `{{words}}` gives karaoke word spans, `.rk-active` marks the current word; `captions.js` can define `window.__rkCaptionHook(markup, activeWord)`.
- **SFX** — AI-generated Stable Audio 3 Small SFX, placed at any global time with volume. No event-count cap: stack and overlap as many as the timeline needs.

## Audio

- Kokoro narration (54 voices, local ONNX, no API key).
- AI SFX via audio.cpp (no API key, model auto-downloads once) — unlimited events.
- Optional background music mixed under narration.
- Pre-recorded narration per scene.
- Word-level caption timing from faster-whisper.
- The full mix is exposed to visuals through `rk.audio` / `--rk-a-*`.

## Graphics

A separate `GraphicProject` renders single slides at platform-exact sizes from the same HTML/CSS/JS: Instagram carousels and single posts, YouTube thumbnails (1280x720), YouTube banners (2560x1440 — the engine also exports the 1546x423 safe crop and a guides preview) and transparent logo packs.

## Limits to know

- The browser is the only visual surface; native apps and OS windows are out of scope.
- CSS transitions and wall-clock timers break determinism; use `rk.t`, rAF or CSS animations.
- A scene is captured from its own HTML/CSS/JS; anything that requires a real camera/microphone does not apply.
- AI image generation is intentionally not part of the creative surface; code is the medium.

If it can run in a browser at 60fps, RenderKit can render it. The remaining limit is the agent's imagination and the scene's performance budget.

## Motion design (v8.1)

Cheap animation was the second bug: scenes that sit still read as slides, and per-frame motion JS was too much work for most agents. v8.1 puts a motion director in the engine - a declarative `scene.motion` plan (camera, stagger choreography, kinetic typography, particles, parallax) the engine executes every frame, the same tools as `rk.motion.*` from scene js, `react:{on:'word'}` narration pulses, and a life floor that animates any scene left static (never when motion is authored, never for graphics). Full param tables and recipes: [MOTION.md](MOTION.md), `renderkit_motion_guide()`.
