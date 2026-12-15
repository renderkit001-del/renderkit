# Examples

Each project is a complete video authored in HTML/CSS/JS, with narration, AI image prompts and custom caption styling. They are ready to render locally or through GitHub Actions.

| File | Video | Format | Scenes | Voice | Notes |
| --- | --- | --- | --- | --- | --- |
| `discipline.json` | How to Build Discipline | 1920x1080 60fps | 5 | af_heart | Cinematic typography, 4 AI images, streak dots, reveal animations |
| `focus-vertical.json` | Deep Work in 60 Seconds | 1080x1920 60fps | 4 | bf_emma | Vertical typography, SVG progress ring, karaoke captions |
| `night-city.json` | Neon District | 1920x1080 60fps | 4 | am_michael | Noir story, typewriter text, monospace captions |
| `code-loop.json` | How a Loop Works | 1920x1080 60fps | 4 | af_bella | Typographic code explainer, no images, fastest first render |
| `ai-agent-day.json` | What an AI Agent Does All Day | 1080x1920 60fps | 4 | am_adam | Vertical AI explainer, orbit rings, memory grid, violet captions |
| `sfx-demo.json` | Sound Design, in Code | 1920x1080 60fps | 3 | af_bella | Procedural whooshes/impacts/risers mixed under narration |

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
- Every scene has `narration` (Kokoro), `html`/`css`/`js` (your visuals), and optionally `images` (Cloudflare Workers AI).
- Captions use `{{words}}` and custom CSS; `.rk-active` is the current word for karaoke highlighting.
- Scenes keep the bottom ~12% clear for captions (the caption layer is global).
- Animations use CSS keyframes or `requestAnimationFrame` with `rk.t`; the renderer freezes real time, so do not use CSS transitions for motion.

## Write your own

```bash
renderkit init my-video --id my-video --title "My video" --vertical
renderkit render my-video/project.json --out out
```

See `docs/SPEC.md` for every field and token.


## Graphics

| File | Kind | Size |
| --- | --- | --- |
| `graphics/instagram-carousel-discipline.json` | Instagram carousel (3 slides) | 1080x1350 |
| `graphics/instagram-single-focus.json` | Instagram single post | 1080x1350 |
| `graphics/youtube-thumbnail-loop.json` | YouTube thumbnail | 1280x720 |
| `graphics/youtube-banner-renderkit.json` | YouTube banner (safe area respected) | 2560x1440 |
| `graphics/logo-renderkit.json` | Transparent logo pack | 1080x1080 |

Render locally:

```bash
renderkit graphic examples/graphics/instagram-carousel-discipline.json --out out
```

Or through Actions:

```bash
# MCP: renderkit_create_graphic with the JSON contents
```
