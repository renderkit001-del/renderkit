# Examples

Each project is a complete video authored in HTML/CSS/JS, with narration, custom caption styling, transitions, AI-generated SFX and code-only visuals. They are ready to render locally or through GitHub Actions.

| File | Video | Format | Scenes | Voice | Notes |
| --- | --- | --- | --- | --- | --- |
| `discipline.json` | How to Build Discipline | 1920x1080 60fps | 5 | af_heart | Cinematic typography, code-only visuals, streak dots, reveal animations |
| `focus-vertical.json` | Deep Work in 60 Seconds | 1080x1920 60fps | 4 | bf_emma | Vertical typography, SVG progress ring, karaoke captions |
| `night-city.json` | Neon District | 1920x1080 60fps | 4 | am_michael | Noir story, typewriter text, monospace captions |
| `code-loop.json` | How a Loop Works | 1920x1080 60fps | 4 | af_bella | Typographic code explainer, no images, fastest first render |
| `ai-agent-day.json` | What an AI Agent Does All Day | 1080x1920 60fps | 4 | am_adam | Vertical AI explainer, orbit rings, memory grid, violet captions |
| `sfx-demo.json` | Sound Design, in Code | 1920x1080 60fps | 3 | af_bella | AI-generated whooshes/impacts/risers mixed under narration |
| `creative-freedom.json` | Creative Freedom, From Scratch | 1920x1080 60fps | 4 | af_nova | v5 showcase: custom code-authored shutter transition, 8 stacked AI SFX, uncapped sound design |
| `creative-layers-v6.json` | Every Creative Layer, One Video | 1920x1080 60fps | 5 | af_heart | v6 showcase: beat-synced layouts (`rk.beat`/`--rk-cue`), audio-reactive glow (`rk.audio`), RKFX springs/tracks, 2D bone-rig character, 3D projected cube, custom shutter transition |
| `creative-depth-v7.json` | Creative Depth: Every Layer Unlocked | 1920x1080 60fps | 6 | af_heart | v7 showcase: sentence-locked `data-rk-swap`/`rk.beatSwap` panels, `--rk-shue` per-sentence recolouring, 40-transition library with per-scene overrides (`flash`/`whip`/`glitch`/`doors`/`cube`) + `auto`, the auto sound design (`sound.auto`), audio-reactive bars |
| `boy-home-vs-gym.json` | Home vs Gym: The Room Wins | 1920x1080 60fps | 4 | am_onyx | v8 draw-it flagship: the boy typed in a drawn home room, curling a drawn dumbbell in a drawn gym (`rk.vec`/`rk.human`), 28-emotion palette, AI BGM from the arc, authored transitions - and a v8.1 camera personality per scene, kinetic hint titles, ambient particles, breathing/word-reacting figures |
| `motion-showcase.json` | RenderKit v8.1: The Motion Release | 1920x1080 60fps | 4 | am_onyx | **v8.1 flagship**: all four motion disciplines in one video - parallax skyline dolly, char-flip kinetic typography with wave idle, spring-staggered stat deck with word pops, confetti payoff. Every move is a declarative `scene.motion` plan; zero per-frame motion JS |

## Render one locally

```bash
renderkit render examples/discipline.json --out out
```

## Render through GitHub Actions (parallel chunks)

```bash
export GH_PAT=...
renderkit trigger examples/code-loop.json --render-id code-loop-001 --wait
```

Or with the MCP server:

```json
{ "project": "<contents of examples/discipline.json>", "wait": true }
```

## Structure

- `id` is the release tag suffix and gallery id (`render-discipline-001`).
- Every scene has `narration` (Kokoro), `html`/`css`/`js` (your visuals), and optionally URL images.
- **v8.1**: every scene can also carry a declarative `motion` plan (camera/stagger/text/particles/parallax) the engine executes per frame - see [docs/MOTION.md](../docs/MOTION.md). Scenes with no motion anywhere automatically get the subtle engine life floor (drift + ambient dust).
- Captions use `{{words}}` and custom CSS; `.rk-active` is the current word for karaoke highlighting.
- Scenes keep the bottom ~12% clear for captions (the caption layer is global).
- Animations use CSS keyframes or `requestAnimationFrame` with `rk.t`; the renderer freezes real time, so do not use CSS transitions for motion.

## Write your own

```bash
renderkit init my-video --id my-video --title "My video" --vertical
renderkit render my-video/project.json --out out
```

See `docs/SPEC.md` for every field and token.


## Long-form videos

Five code-only videos, each about two minutes, with dip transitions, procedural SFX and captions. Total runtime is about ten minutes.

| File | Video | Scenes | Voice | Notes |
| --- | --- | --- | --- | --- |
| `long/discipline-system-long.json` | The Discipline System | 10 | af_heart | Code-only field guide, streak grid, friction sliders |
| `long/deep-work-long.json` | Deep Work: The Door | 6 | bf_emma | Vertical, door and dial visuals |
| `long/ai-agent-long.json` | How an AI Agent Thinks | 6 | am_adam | Loop, tools, memory, error, guardrails |
| `long/code-craft-long.json` | The Craft of Code | 6 | af_bella | Code typography, tests, refactor |
| `long/neon-night-long.json` | Neon District: Night Stories | 5 | am_michael | Noir rain, window, train, dawn |

## Graphics

| File | Kind | Size |
| --- | --- | --- |
| `graphics/instagram-carousel-discipline.json` | Instagram carousel (3 slides) | 1080x1350 |
| `graphics/instagram-single-focus.json` | Instagram single post | 1080x1350 |
| `graphics/youtube-thumbnail-loop.json` | YouTube thumbnail | 1280x720 |
| `graphics/youtube-thumbnail-renderkit.json` | YouTube thumbnail (strong CTR layout: 3 words, focal arrow, high contrast) | 1280x720 |
| `graphics/youtube-banner-renderkit.json` | YouTube banner (all readable content inside the 1546x423 safe strip; `-safe.png` + `-guides.png` exported) | 2560x1440 |
| `graphics/logo-renderkit.json` | Transparent logo pack | 1080x1080 |

Render locally:

```bash
renderkit graphic examples/graphics/instagram-carousel-discipline.json --out out
```

Or through Actions:

```bash
# MCP: renderkit_create_graphic with the JSON contents
```
