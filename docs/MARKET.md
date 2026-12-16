# Market context (2026-2027)

The AI video market split into three layers:

1. **Generative video models** — Sora, Veo, Kling and Runway generate short photoreal clips (roughly 8-20s at 1080p+, Kling Pro up to ~2min) with native audio on some models. Their remaining weakness is *control*: getting the exact storyboard, text, product or brand look, not a plausible variant. See [NisAI's 2026 field guide](https://nisai.dev/guides/ai-video-generation-2026) and [InVideo's model comparison](https://invideo.io/blog/kling-vs-sora-vs-veo-vs-runway).
2. **Programmatic video** — Remotion (React, source-available, paid above three seats) and Motion Canvas (TypeScript, MIT) turn code into video. They are strong at data-driven product videos and explainers, but their licensing and browser/Node setup are designed for developers, not for an AI agent that only has a URL. See [Remotion](https://www.remotion.dev), the [Remotion vs Motion Canvas comparison](https://rendercomp.com/blog/remotion-vs-motion-canvas-comparison) and the [2026 three-way comparison with Revideo](https://www.pkgpulse.com/guides/remotion-vs-motion-canvas-vs-revideo-programmatic-video-2026).
3. **Template APIs** — Creatomate, Shotstack and JSON2Video render a template plus JSON data into an MP4 through a paid cloud API. Strong for high-volume simple cuts, weak when the creative must be exactly yours; every render is metered. See [Shotstack's API comparison](https://shotstack.io/learn/best-video-editing-api) and [pricing comparisons](https://json2video.com/how-to/creatomate-alternative).

## What the leaders had that v5 lacked (and v6 closes)

- **Audio visualization** — Remotion ships `getAudioData()` / `visualizeAudio()` and a bar/waveform component ecosystem ([docs](https://www.remotion.dev/docs/audio/visualization)). v6 answers with the `rk.audio` band envelope + `--rk-a-*` CSS vars, computed locally from the final mix with no JavaScript bundle.
- **Choreographed animation primitives** — Motion Canvas's generator-driven tweens and Remotion's `spring()`/`interpolate()` ([spring](https://www.remotion.dev/docs/springs)) are why developer videos feel alive. v6 answers with RKFX injected into every scene: `rk.spring`, `rk.track` keyframes, 18 easings, noise and color helpers - zero install.
- **Preset component marketplaces** — RemotionUI sells audio-reactive bars, pulsing circles and audiogram templates ([example](https://remotionui.com/blog/why-your-audio-visualizer-renders-flat)). RenderKit refuses presets on principle, so v6 gives the same *capabilities* (bars, waves, pulses) as APIs the agent composes itself - full creative freedom instead of a rented look.
- **Rich timeline editing** — template APIs expose track/keyframe editors in the browser. v6's beat sync is stronger for narration video: the timeline is the script itself, and the engine resolves which sentence/word is live at every frame.

## RenderKit's position

- **Code-first, not model-first**: the creative artifact is HTML/CSS/JS. Any agent that can write code can produce any visual, from typography and data visualisation to WebGL and Three.js, without waiting for a generative clip to match a storyboard.
- **Deterministic 60fps**: the virtual clock makes rAF/timers/CSS animations reproducible, which matters for brands, series and programmatic variants.
- **Zero-install MCP**: the agent only adds a URL. There is no repo clone, Python, Playwright, Chromium or model installation on the agent machine; GitHub Actions does the heavy work in isolation.
- **AI without API keys**: Kokoro voice, faster-whisper captions and Stable Audio 3 Small SFX run locally; the SFX model downloads automatically once. No per-second generative-video bill, and since v6 no image-gen quota either.
- **Scale without races**: parallel chunk rendering, a serialised gallery lock and batch MCP dispatch make 10 or 100 videos a queueing problem, not a rewrite.
- **Social graphics as code**: carousels, thumbnails, banners (with safe-area exports) and logos are the same code surface, so an agent can ship a whole campaign from one prompt.

RenderKit is not trying to beat Veo at photorealism. It is the **control layer** for teams and agents that need exact, repeatable, code-authored video and graphics at 60fps, with no install and no vendor per-second meter.
