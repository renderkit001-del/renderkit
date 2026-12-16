# Creative surface: what is possible

RenderKit has no templates or presets. The engine gives an agent a deterministic browser stage and a small timing API; everything else is ordinary web code.

## Visuals

- **HTML/CSS** — any layout, typography, grid, glassmorphism, blend modes, masks, clip-path, gradients, filters, scroll effects. CSS animations are paused and seeked deterministically; CSS transitions are discouraged because they run on wall time.
- **SVG** — vector illustrations, animated paths, charts, diagrams, dataviz.
- **Canvas 2D / WebGL / WebGPU** — particles, shaders, 3D scenes, Three.js, PixiJS, D3, GSAP, anime.js, Lottie. Bundle any framework with `assets` (`{{asset:gsap.min.js}}`); the browser runs it.
- **Custom fonts** — bundle woff2/ttf files as assets and use `@font-face`.
- **Arbitrary data** — `project.data` and `scene.data` are available as `rk.project.data` / `rk.data`; drive charts, tickers, maps, code typography or simulations from JSON.
- **Video/image assets** — optional URL assets can be copied into the bundle. There is no AI image generation; demos are code-only.
- **Any aspect ratio** — 1920x1080, 1080x1920, square, or any even size up to 3840.

## Motion

- **`rk.t`** — scene-local time in seconds, updated every frame.
- **`rk.frame`** — exact frame number.
- **`requestAnimationFrame`** — driven by a virtual clock; rAF-based frameworks work deterministically.
- **Timers** — `setTimeout`/`setInterval` also follow the virtual clock.
- **CSS keyframes** — paused and seeked by `animation.currentTime`.
- **Transitions** — `dip`, `fade`, `slide`, `zoom`, `wipe` are generic entrance/exit primitives; the scene design is untouched. Type `custom` removes the last preset entirely: the transition overlay is your own HTML/CSS/JS (the overlay container itself is transparent), driven by `--rk-pin`/`--rk-pout` CSS properties or a `window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl)` hook called every frame.
- **Captions** — custom HTML/CSS; `{{words}}` gives karaoke word spans, `.rk-active` marks the current word; `captions.js` can define `window.__rkCaptionHook(markup, activeWord)`.
- **SFX** — AI-generated Stable Audio 3 Small SFX, placed at any global time with volume. No event-count cap: stack and overlap as many as the timeline needs.

## Audio

- Kokoro narration (54 voices, local ONNX, no API key).
- AI SFX via audio.cpp (no API key, model auto-downloads once) — unlimited events.
- Optional background music mixed under narration.
- Pre-recorded narration per scene.
- Word-level caption timing from faster-whisper.

## Graphics

A separate `GraphicProject` renders single slides at platform-exact sizes from the same HTML/CSS/JS: Instagram carousels and single posts, YouTube thumbnails (1280x720), YouTube banners (2560x1440, 1546x423 safe area) and transparent logo packs.

## Limits to know

- The browser is the only visual surface; native apps and OS windows are out of scope.
- CSS transitions and wall-clock timers break determinism; use `rk.t`, rAF or CSS animations.
- A scene is captured from its own HTML/CSS/JS; anything that requires a real camera/microphone does not apply.
- AI image generation is intentionally not part of the creative surface; code is the medium.

If it can run in a browser at 60fps, RenderKit can render it. The remaining limit is the agent's imagination and the scene's performance budget.
