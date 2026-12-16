# Market context (2026-2027)

The AI video market split into three layers:

1. **Generative video models** — Sora, Veo, Kling and Runway generate short photoreal clips (roughly 8-20s at 1080p+, Kling Pro up to ~2min) with native audio on some models. Their remaining weakness is *control*: getting the exact storyboard, text, product or brand look, not a plausible variant. See [NisAI's 2026 field guide](https://nisai.dev/guides/ai-video-generation-2026) and [InVideo's model comparison](https://invideo.io/blog/kling-vs-sora-vs-veo-vs-runway).
2. **Programmatic video** — Remotion (React, source-available, paid above three seats) and Motion Canvas (TypeScript, MIT) turn code into video. They are strong at data-driven product videos and explainers, but their licensing and browser/Node setup are designed for developers, not for an AI agent that only has a URL. See [Remotion](https://www.remotion.dev) and the [Remotion vs Motion Canvas comparison](https://rendercomp.com/blog/remotion-vs-motion-canvas-comparison).
3. **Agentic production** — agents now plan, assemble and edit video in stages (campaign, production, distribution). The hard part is giving the agent a reliable render surface with validation, retries and observability. See [a16z on agentic video editing](https://a16z.com/its-time-for-agentic-video-editing) and [Monday's 2027 platform guide](https://monday.com/blog/ai-agents/ai-for-video-creation).

## RenderKit's position

- **Code-first, not model-first**: the creative artifact is HTML/CSS/JS. Any agent that can write code can produce any visual, from typography and data visualisation to WebGL and Three.js, without waiting for a generative clip to match a storyboard.
- **Deterministic 60fps**: the virtual clock makes rAF/timers/CSS animations reproducible, which matters for brands, series and programmatic variants.
- **Zero-install MCP**: the agent only adds a URL. There is no repo clone, Python, Playwright, Chromium or model installation on the agent machine; GitHub Actions does the heavy work in isolation.
- **AI without API keys**: Kokoro voice, faster-whisper captions and Stable Audio 3 Small SFX run locally; the SFX model downloads automatically once. No per-second generative-video bill.
- **Scale without races**: parallel chunk rendering, a serialised gallery lock and batch MCP dispatch make 10 or 100 videos a queueing problem, not a rewrite.
- **Social graphics as code**: carousels, thumbnails, banners and logos are the same code surface, so an agent can ship a whole campaign from one prompt.

RenderKit is not trying to beat Veo at photorealism. It is the **control layer** for teams and agents that need exact, repeatable, code-authored video and graphics at 60fps, with no install and no vendor per-second meter.
