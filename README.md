# RenderKit

**Turn a link, a prompt and an AI agent into a finished 60fps video.**

**Live:** [Gallery](https://renderkit001-del.github.io/renderkit/) · [MCP endpoint](https://renderkit-mcp.renderkit-mcp.workers.dev/mcp) · [Repository](https://github.com/renderkit001-del/renderkit)

**v2:** social graphics (Instagram carousels/posts, exact YouTube banner/thumbnail, transparent logos), procedural + Stable Audio SFX, a paginated gallery built for 100k videos, richer MCP tools and self-deleting InstaBox previews.

RenderKit is a full creative video engine with no templates and no presets. An AI agent writes the script, the plan, the HTML/CSS/JS for every scene and the caption styling. RenderKit renders those scenes frame by frame in Chromium, narrates them with Kokoro, aligns captions with Whisper word timestamps, builds them entirely from code, encodes with FFmpeg at exactly 60fps, and publishes the result to a public gallery.

Everything is controllable from a URL through an MCP endpoint, and every render runs in parallel on GitHub Actions.

```
agent -> project.json (scenes, narration, prompts) -> GitHub Actions
       -> [chunk 1] [chunk 2] [chunk 3]  (60fps Chromium frames)
       -> FFmpeg join + audio + captions  -> release + GitHub Pages gallery
       -> optional InstaBox watch sandbox (auto-deleted)
```

- **Full creative unlock**: every frame is your own HTML, CSS and JavaScript. No template, no preset, no lock-in.
- **Exact 60fps**: a virtual clock freezes real time; `requestAnimationFrame`, timers and CSS animations are seeked deterministically. Two renders are frame-identical.
- **Transitions**: optional dip/fade between scenes with your own duration and colour; no preset effects.
- **Any aspect ratio**: 1920x1080 horizontal and 1080x1920 vertical (or any even size up to 3840), with code-only visuals and optional URL assets.
- **Code-first visuals**: every demo is pure HTML/CSS/JS. Optional image URLs are supported, but no AI image generation is used in the default pipeline or the gallery.
- **Voice + captions**: local Kokoro ONNX TTS (54 voices, no API key) and faster-whisper word-level captions, styled with your own HTML/CSS (karaoke word highlighting included) plus an optional `captions.js` hook for custom motion.
- **Sound design**: procedural SFX synthesis (whooshes, impacts, risers, rain, drones...) with no model and no key, or optional Stable Audio Open Small / Stable Audio 3 Small SFX through `stable-audio-tools` (Hugging Face gated; set `HF_TOKEN`). Effects are placed on the timeline and mixed under narration.
- **Social graphics**: Instagram carousels and single posts, exact 2560x1440 YouTube banners with the 1546x423 safe area respected, 1280x720 thumbnails and transparent logo packs. Every slide is HTML/CSS/JS, rendered by Chromium and published to the Graphics tab.
- **Scalable gallery**: 100 videos per page, pages fetched only while scrolling, hover video previews, search, filters and a Graphics section.
- **Parallel backend**: the timeline is split into whole-scene chunks and rendered on GitHub-hosted runners concurrently, then joined and muxed.
- **URL control**: an MCP server (stdio or streamable HTTP) exposes rendering, status, gallery, image generation and InstaBox previews to any agent.
- **Public gallery**: GitHub Pages shows every video with posters, search, filters, captions and download links.

---

## Repository layout

```
renderkit/
├── renderkit/            Python engine (spec, timeline, assets, voice, captions, browser, encode, render, instabox, github, gallery, mcp_server, cli)
├── engine/tests/         50+ unit tests + a deterministic end-to-end render test
├── examples/             ready-to-render projects (discipline, focus, neon noir, code explainer)
├── gallery/              static GitHub Pages gallery (vanilla JS, no build step)
├── mcp-worker/            public MCP endpoint on Cloudflare Workers
├── scripts/               repo bootstrap (secrets, Pages, branches) + job pruning
├── docs/                  architecture, spec, MCP, Actions, InstaBox
└── .github/workflows/     render (parallel chunks), ci, cleanup, deploy-mcp
```

## Quick start (local, one machine)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,mcp]"
python -m playwright install chromium
# first run downloads Kokoro (~340MB) and Whisper base.en (~150MB) into ~/.cache/renderkit
renderkit render examples/code-loop.json --out out
```

Open `out/video.mp4`. It is H.264 + AAC, 60fps, with captions burned in and `captions.srt`/`captions.vtt` beside it.

Create your own project:

```bash
renderkit init my-video --id my-video --title "My video" [--vertical]
renderkit validate my-video/project.json
renderkit render my-video/project.json --out out
```

A project is a JSON file. The smallest useful one looks like this:

```json
{
  "id": "discipline-intro",
  "title": "Discipline is a system",
  "width": 1920,
  "height": 1080,
  "fps": 60,
  "voice": { "provider": "kokoro", "voice": "af_heart" },
  "captions": { "html": "<div class=\"rk-caption\">{{words}}</div>" },
  "scenes": [
    {
      "id": "hook",
      "narration": "Discipline is not a feeling. It is a system you build for the days you do not feel like it.",
      "html": "<div class=\"hero\"><h1>DISCIPLINE IS A SYSTEM</h1></div>",
      "css": ".hero{position:absolute;inset:0;display:grid;place-items:center;background:#05070c;color:#fff;font:800 120px system-ui}",
      "images": [
        { "name": "bg", "prompt": "cinematic dark concrete architecture, teal light, minimal, 35mm" }
      ]
    }
  ]
}
```

Every scene can also use `js` (executed at load with a virtual clock), `data` (arbitrary JSON for your code), `duration` (optional), `audio` (pre-recorded narration), and `background`. See [docs/SPEC.md](docs/SPEC.md) for the full schema.

### Render pipeline

1. **Assets** — optional URL images/files are copied into the bundle; demos are code-only.
2. **Voice** — Kokoro v1.0 ONNX, sentence-chunked for long text, 24kHz mono WAV.
3. **Timeline** — scene duration = `lead_in + narration + tail` (or explicit `duration`), snapped to exact frames at `fps`.
4. **Captions** — faster-whisper transcribes the generated narration at 16kHz and returns word timestamps; cues are grouped and offset into global time. Silent scenes fall back to deterministic linear timing.
5. **Chunk plan** — whole scenes are grouped into chunks (default ≤25s, ≤12 chunks); no scene is ever split.
6. **Frames** — Chromium (Playwright) loads each scene once, then seeks `t = frame/fps` through a virtual clock and screenshots every frame straight into FFmpeg's stdin (PNG or JPEG).
7. **Transitions** — optional `transition` dips each scene to a colour and back, rendered as an overlay at capture time.
8. **Join** — segments are concatenated, narration, optional music and SFX are muxed, captions are already burned in; poster, GIF preview and sidecar VTT/SRT are produced.

## GitHub Actions backend (parallel renders)

RenderKit commits the project spec to the `render-jobs` branch and dispatches a `render.request` event. The workflow runs `prepare` once (images, voice, captions, plan), renders each chunk in parallel (`max-parallel: 8`), then joins, publishes a release and updates the Pages gallery.

Required repository secrets (set once with `scripts/bootstrap.py`):

| Secret | Purpose |
| --- | --- |
| `CLOUDFLARE_API_TOKEN` | Worker deployment (optional URL image fetching) |
| `CF_ACCOUNT_ID` | Cloudflare account id |
| `INSTABOX_API_KEY` | Optional preview sandboxes |
| `GH_PAT` | MCP worker dispatch + job spec pruning |

```bash
export GH_PAT=... CLOUDFLARE_API_TOKEN=... CF_ACCOUNT_ID=... INSTABOX_API_KEY=...
python scripts/bootstrap.py --repo renderkit001-del/renderkit
```

Trigger a render:

```bash
renderkit trigger examples/discipline.json --render-id discipline-001 --wait
# or
curl -X POST -H "Authorization: Bearer $GH_PAT" -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/renderkit001-del/renderkit/dispatches \
  -d '{"event_type":"render.request","client_payload":{"render_id":"discipline-001","project_path":"jobs/discipline-001.json","project_branch":"render-jobs"}}'
```

The run URL and the release tag `render-<id>` are returned. Outputs:

- Release: `https://github.com/renderkit001-del/renderkit/releases/tag/render-<id>` with `video.mp4`, `poster.jpg`, `captions.vtt`, `captions.srt`.
- Gallery: `https://renderkit001-del.github.io/renderkit/` (video embedded when ≤90MB, release link otherwise).

### The "GitHub cancelled my old job" problem

GitHub's default `concurrency` group cancels older runs when a newer commit or dispatch arrives, and it also cancels *pending* runs in the same group. Render jobs are long, so this workflow:

- uses a **unique group per render**: `render-${{ render_id }}` (never the workflow-wide default),
- sets **`cancel-in-progress: false`**,
- only a re-submitted *pending* duplicate with the same id can be replaced; a running render is never cancelled,
- keeps CI (`ci.yml`) in its own cancelling group, because superseded test runs have no value.

Details in [docs/ACTIONS.md](docs/ACTIONS.md).

## MCP: control everything from a URL

The MCP server exposes RenderKit to Claude Code, Cursor, Codex or any MCP client. It is the layer an AI agent uses to turn a topic into a finished video.

```json
{
  "mcpServers": {
    "renderkit": { "command": "renderkit", "args": ["mcp", "--stdio"] }
  }
}
```

HTTP (streamable) with an optional bearer token:

```bash
renderkit mcp --http --host 0.0.0.0 --port 8000 --path /mcp --token "$MCP_TOKEN"
```

A public endpoint is deployed as a Cloudflare Worker:

```
https://renderkit-mcp.renderkit-mcp.workers.dev/mcp
```

Tools: `renderkit_render_video`, `renderkit_render_status`, `renderkit_list_videos`, `renderkit_get_video`, `renderkit_create_graphic`, `renderkit_list_graphics`, `renderkit_get_graphic`, `renderkit_generate_sfx`, `renderkit_generate_voice` (local MCP only), `renderkit_transcribe`, `renderkit_instabox_upload`, `renderkit_instabox_delete`, `renderkit_instabox_cleanup`, `renderkit_validate_spec`, `renderkit_voices`, `renderkit_gallery_stats`, `renderkit_capabilities`, plus the `gallery://index` resource.

An agent workflow (this is the whole product):

1. Ask the agent for a topic, e.g. *"make a video on how to build discipline"*.
2. The agent writes a script, then a project spec: scene HTML/CSS/JS, narration, optional URL assets, caption style.
3. `renderkit_validate_spec` → `renderkit_render_video` (dispatches the parallel render).
4. `renderkit_render_status` → `renderkit_get_video` → returns the gallery/player/release URLs.

Full tool reference, worker deployment and agent playbook: [docs/MCP.md](docs/MCP.md).
Sound design: [docs/SFX.md](docs/SFX.md) · Social graphics: [docs/GRAPHICS.md](docs/GRAPHICS.md)

## Gallery

`gallery/` is a dependency-free static site. `media/index.json` is a small manifest; each `media/pages/0001.json` holds up to 100 videos and the UI fetches pages only while scrolling, so a 100,000-video gallery never loads one giant JSON. Features: tabs for Videos and Graphics, search, orientation and tag filters, sorting, hover video previews, responsive cards, modal player with WebVTT captions, SRT download, InstaBox preview links and copy-link deep links (`#v/<id>`, `#g/<id>`).

## Social graphics

```bash
renderkit graphic examples/graphics/instagram-carousel-discipline.json --out out
```

A `GraphicProject` has a `kind` (platform target) and one or more `slides`, each with its own HTML/CSS/JS. Outputs are platform-exact PNG/JPEG (with YouTube/Instagram file-size limits enforced), a 60fps preview MP4 and a ZIP for carousels. `publish_graphic_to_github` adds it to the Graphics tab.

| Kind | Size | Notes |
| --- | --- | --- |
| `instagram_carousel` | 1080x1350 | 1-20 slides, ZIP pack |
| `instagram_single` | 1080x1350 | One post |
| `youtube_thumbnail` | 1280x720 | 2MB limit, JPEG fallback |
| `youtube_banner` | 2560x1440 | 6MB limit; 1546x423 safe area |
| `logo` | 1080x1080 | Transparent PNG, 1-4 variants |

## Sound design

Add `sfx` events to any project (global timeline):

```json
"sfx": [
  {"name": "whoosh", "prompt": "cinematic whoosh", "start": 0.0, "duration": 1.5, "volume": 0.7},
  {"name": "impact", "prompt": "deep boom with sub", "start": 2.5, "duration": 1.2, "volume": 0.9}
]
```

The default provider is procedural: deterministic, zero-key synthesis that runs on any CPU runner. `render.sfx_provider = "stable-audio"` uses Stable Audio Open Small / Stable Audio 3 Small SFX through `stable-audio-tools`; those models are gated on Hugging Face, so set `HF_TOKEN` and accept the license. If the model is unavailable, RenderKit falls back to procedural synthesis and never blocks a render.

## InstaBox previews

After the join job, RenderKit can create an InstaBox machine (`agent-browser` template), upload `video.mp4` plus a watch page, start a static server and publish an HTTPS port. The public URL is stored in the gallery as a temporary "Watch on InstaBox" link. A scheduled cleanup deletes renderkit sandboxes older than 6 hours (configurable) so storage never accumulates for the next agent.

```bash
renderkit instabox upload --video out/video.mp4 --title "My video" --ttl 6
renderkit instabox cleanup --max-age 6
```

## Determinism and quality notes

- **60fps is exact**: frames are generated at `fps` and encoded with `-r fps`; the join asserts the final fps matches the project.
- **Deterministic animations**: rAF/timers/`performance.now`/`Date.now` run on a virtual clock; CSS animations are paused and seeked. CSS *transitions* run on real time and should be avoided for motion.
- **Captions**: use CSS animations for caption effects; the cue content itself is a deterministic function of time.
- **Fonts**: runners use system fonts. For a specific typeface, bundle it with `assets` (`{{asset:font.woff2}}` inside `@font-face`) or use a system stack.
- **Parallel chunks**: chunks always contain whole scenes; each chunk renders from t=0 for its own scenes, so joining is a plain concat.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Render run stays queued / older run cancelled | Unique `render-<id>` concurrency groups are already configured. Do not add a workflow-wide `concurrency: github.workflow`; give each render a distinct id. |
| First render is slow | Models (Kokoro ~340MB, Whisper ~150MB, Chromium ~170MB) are downloaded once and cached by Actions cache. |
| `Whisper` returns no words | The engine resamples narration to 16kHz before transcription; silent scenes use linear timing. |
| Video missing from Pages | GitHub Pages has a 100MB file limit; files >90MB stay on the release and the gallery links there. |
| Private repo Pages 404 | GitHub Free Pages requires a public repository (or Pro/Team for private). |
| InstaBox upload fails | The API key may be revoked/expired; previews are optional and never block a render. Previews also self-delete at TTL. |
| Stable Audio SFX is not used | The model is gated on Hugging Face. Set `HF_TOKEN` and accept the model license; otherwise the procedural engine is used (it always works). |
| `renderkit mcp` HTTP 404 | Mount path must match the client URL (`--path /mcp` → `https://host/mcp`). |
| Optional image URL missing | The engine falls back to a designed gradient and keeps rendering; demos are code-only. |

## Examples

| Project | Format | Scenes | What it shows |
| --- | --- | --- | --- |
| `examples/discipline.json` | 1920x1080 | 5 | Cinematic typography, code-only visuals, streak animation, custom captions |
| `examples/focus-vertical.json` | 1080x1920 | 4 | Vertical storytelling, big type, SVG dial, karaoke captions |
| `examples/night-city.json` | 1920x1080 | 4 | Noir stills, typewriter text, monospace captions |
| `examples/code-loop.json` | 1920x1080 | 4 | Typographic code explainer, no images, fast first render |
| `examples/ai-agent-day.json` | 1080x1920 | 4 | AI-agent loop explainer, vertical, violet karaoke captions |
| `examples/sfx-demo.json` | 1920x1080 | 3 | Procedural SFX mixed under narration |
| `examples/graphics/*.json` | 1080x1350 / 1280x720 / 2560x1440 / 1080x1080 | 1-3 | Carousel, single post, thumbnail, banner, logo |
| `examples/long/*.json` | 1920x1080 / 1080x1920 | 5-10 | Five ~2-minute code-only videos with transitions and SFX |
| `examples/graphics/*.json` | various | 1-3 | Carousel, thumbnail, banner, logo, single post |

Render one:

```bash
renderkit trigger examples/discipline.json --render-id discipline-001
```

## Development

```bash
pip install -e ".[dev,mcp]"
python -m playwright install chromium
pytest -q
```

The test suite covers the spec schema, timeline math, chunk planning, audio placement, caption grouping/offsets, gallery merging, InstaBox request headers, image fallbacks, and an end-to-end Chromium → FFmpeg render that asserts 60fps and byte-identical output across two runs.

## License

MIT
