# RenderKit

**Turn a link, a prompt and an AI agent into a finished 60fps video.**

**Live:** [Gallery](https://renderkit001-del.github.io/renderkit/) · [MCP endpoint](https://renderkit-mcp.renderkit-mcp.workers.dev/mcp) · [Repository](https://github.com/renderkit001-del/renderkit)

**v9.5:** the **SEAMLESS + self-hosted-models release** — the last two structural quality seams are gone. **(1) Two-scene boundary transitions**: `window.__rkBoundaryCustom(p, layerA, layerB, ov, ctx)` makes the two scenes A→B **overlap and both stay alive through the seam** — A renders its final frames while B renders its first ones, and the agent's code composes the two live layers (pushes, wipes, zoom-throughs, whip pans, doors, glitch slices, 3D rolls, parallax crosses, liquid rises). The old dip-plate + hard-cut + entrance-plate seam — and the empty mid-transition frames it produced — is structurally impossible now; transitions without the boundary hook keep the exact v8 overlay model. **(2) The ambient depth floor**: `scene.motion.depth` (default `auto`) layers a **mood-reactive key-light bloom, parallax bokeh orbs, top-light wash, edge vignette and film grain** under and over every scene — the lighting follows the 28-emotion arc and pulses with the narration, so flat single-fill backgrounds are gone **on every video, not per-project**. **(3) Self-hosted keyless models**: the 28-emotion classifier (DistilBERT go_emotions ONNX int8, 67MB — 2× faster than the old RoBERTa) and the AI BGM (SkyTNT midi-model tv2o-medium, Apache-2.0 inference adapted) are **vendored into this monorepo** (`vendor/emotion`, `vendor/bgm`) with weights on **this repo's own `model-host-v1` GitHub release** (GitHub CDN in Actions, HuggingFace fallback, `~/.cache` warm after the first run) — the suspended third-party host repos can never break an install again, and CI never re-downloads on a warm cache (whisper's HF cache is preserved too). **(4) The gallery orientation chips render on first load** (the "vertical filter looks dead" bug), publish retries are deadline-bounded (a stuck publish can no longer burn 15 minutes), reel captions sit inside the platform safe area, and the multi-BGM mix is level-normalised between renderers.

**v9:** the **storytelling-music release** — **`bgm_tracks`: one AI-composed track per act of the story** (calm opening → tense middle → triumphant end). Each track is composed from **its own act's dominant sentence emotion** (the 28-emotion model, neutral-aware: neutral keeps an act only when the sentences back it up) or a **pinned mood** (`{id, source, scenes, mood, crossfade}`), and neighbours blend with **equal-power crossfades** so the music itself tells the story. A typo'd mood used to silently compose neutral music — it now fails validation up front. **The emotional model is finally visible**: every gallery entry publishes `emotion` (available, dominant mix, arc) and `bgm` (per-act moods, tempo/key), so anyone can verify the 28-emotion layer actually ran. **Agent speed**: `renderkit_start_here` returns the whole pipeline + a spec skeleton in ONE call; the worker serves `GET /` (JSON landing with the exact MCP URL), `/.well-known/mcp.json`, `/health` and its own **permissive `robots.txt`** (countering the Cloudflare workers.dev content-signal default that tells AI agents to keep away); `renderkit_emotion_analyze` now **actually scores text** (instant worker-side lexicon preview — the render re-scores with the real go_emotions model); `renderkit_list_videos` pages the gallery; `renderkit_gallery_stats` finally counts **every** video, not just page 1; and dispatch→run matching is race-proof (workflow + commit-sha matched) so batch renders can never poll the wrong run.

**v8.1:** the **motion** release — cheap animation is over. A **motion-design layer** runs inside every stage: `scene.motion` is a compact declarative plan the engine executes every frame (**camera**: dolly/zoom/rotate keyframes, organic drift, handheld shake — `**elements**`: staggered entrances with linear/center/edges/random waves, easings or overshoot springs, idle bob/sway/breathe, timed exits — `**text**`: kinetic typography (word/char rise/slide/flip/blur/scale/mask with wave idle) — `**particles**`: deterministic dust/embers/snow/confetti/bokeh/sparks fields — `**parallax**`: depth layers that ride the camera; depth >1 overshoots it for instant 2.5D). The same tools work imperatively as `rk.motion.*` from scene js, `react:{on:'word'}` pulses any element on **every spoken word** with a spring (anticipation → overshoot → settle), and the **life floor** guarantees **no scene ever sits frozen**: with nothing authored the engine keeps the frame alive with a subtle emotion-aware camera drift + ambient dust — the moment the agent authors motion, the floor steps away (`life: 'off'` opts out; graphics never take the floor). All of it is a pure function of time: deterministic, byte-identical, exact 60fps. The `renderkit_motion_guide` MCP tool ships the full param tables and worked plans, and [`examples/motion-showcase.json`](examples/motion-showcase.json) shows all four disciplines in one video. See [docs/MOTION.md](docs/MOTION.md).

**v8:** the **draw-it** release — the text-only era is over. **A drawing kit** (`rk.vec`: SVG paths, capsules, noise-warped blobs, gradients — plus `rk.human`: a parametric posable figure on the v6 bone rig) turns any script noun into art: *"a boy works at home vs the gym"* now renders an actual boy, in a drawn room, typing — and the same boy curling a dumbbell in a drawn gym (`renderkit_visual_cookbook` ships complete recipes; `examples/boy-home-vs-gym.json` is the full worked flagship). **The 28-emotion mood layer** scores every script sentence with the go_emotions model ([SamLowe/roberta-base-go_emotions](https://huggingface.co/SamLowe/roberta-base-go_emotions), ONNX int8, **keyless** via the [coreselfmastery/emotion](https://github.com/coreselfmastery/emotion) model host) — `rk.emotion` + `--rk-emo-hue/--rk-emo-energy/--rk-emo-valence` make the palette, pacing and transitions follow the script's feelings, and the emotion arc conditions **AI background music** (`music: {source: "ai"}`: the [SkyTNT midi-model](https://github.com/SkyTNT/midi-model) tv2o-medium composes a deterministic mood-matched BGM, hosted keylessly at [coreselfmastery/bgm](https://github.com/coreselfmastery/bgm), looped to the exact video length). **Every prebuilt transition is deleted**: v8 ships zero looks — every boundary carries code the agent authors (`transition: {duration, html, css, js, data}`, per scene, agent-owned timing, `ctx.emotion` included). **And no workflow ever auto-cancels on a new commit** — CI passes queue and running renders are untouchable.

**v7:** the creative-depth release — **sentence sync** (caption cues never cross a sentence boundary; `rk.sentence` + `--rk-sentence/--rk-sp/--rk-shue` expose the sentence being spoken, `__rkSentenceHook` fires on every topic change, and `rk.beatSwap()` / `data-rk-swap` give **one visual per sentence with zero timing code** — the picture cannot lag behind the script), a **40-transition cinematic library** (whip, glitch, doors, blinds, iris, ripple, burn, cube, page-turn... plus per-scene overrides and **type `auto`**: a different deterministic transition at every boundary), an **auto sound design** (`sound: {auto: true}` adds whooshes at scene boundaries, an opening impact and a closing riser, generated and cached like any AI SFX), and **7 story archetypes** (scroll-stopper, listicle, myth-bust, transformation, tutorial, data-story, mini-doc) so a 100-video batch under one branding never repeats a structure.

**v6:** the creative-power release — **beat sync** (`rk.beat` + `--rk-cue/--rk-beat/--rk-word` CSS vars: the picture changes with every cue instead of lagging behind the script), **audio reactivity** (`rk.audio.level/bands` + `--rk-a-*`: visuals breathe with the narration/SFX mix), **RKFX** (a built-in motion library injected into every scene: 18 easings, keyframe tracks, springs, noise, colours, vec3/mat4 3D math, and 2D/3D **bone rigs**), Cloudflare AI image generation fully removed (code is the medium), a 3x faster frame loop, 24-way parallel chunks, instant gallery hover previews, YouTube banner safe-area exports (1546x423 crop + guides), a storytelling playbook MCP tool, and a horizontal/vertical dual gallery UI.

**v5:** full creative freedom pass — unlimited AI SFX events, custom from-scratch transitions (HTML/CSS/JS, no preset look), 500-scene / 200-asset budgets, one-hour scenes, seamless transition seams, self-deleting InstaBox previews on every path, and an MCP lint crash fix.

**v4:** zero-install MCP, batch rendering (100 projects), faster defaults, more transitions, AI-only Stable Audio 3 SFX, social graphics, a 10-minute single-video cut (Instagram carousels/posts, exact YouTube banner/thumbnail, transparent logos), a paginated gallery built for 100k videos, richer MCP tools and self-deleting InstaBox previews.

RenderKit is a full creative video engine with no templates and no presets. An AI agent writes the script, the plan, the HTML/CSS/JS for every scene, the caption styling and (since v6) composes beat-synced, audio-reactive, spring-driven scenes with bone rigs — all from a zero-install MCP URL.

Everything is controllable from a URL through an MCP endpoint, and every render runs in parallel on GitHub Actions.

```
agent -> project.json (scenes, narration, prompts) -> GitHub Actions
       -> [chunk 1] [chunk 2] [chunk 3]  (60fps Chromium frames)
       -> FFmpeg join + audio + captions  -> release + GitHub Pages gallery
       -> optional InstaBox watch sandbox (auto-deleted)
```

- **Full creative unlock**: every frame is your own HTML, CSS and JavaScript — DOM, SVG, canvas, WebGL/WebGPU, any framework you bundle. No template, no preset, no lock-in. See [docs/CREATIVE.md](docs/CREATIVE.md).
- **Motion design (v8.1)**: a static camera on a static card is the #2 cheap-video bug (after text-only). `scene.motion` plans + `rk.motion` js drive a parametric **camera** (dolly/zoom/rotate tracks, drift, shake), **stagger choreography** (center-out/edges/random waves, springs, idle life, timed exits), **kinetic typography**, **deterministic particles** and **depth parallax** — register once, the engine choreographs every frame; `react:{on:'word'}` locks elements to the narration; the **life floor** animates anything the agent left static (and never runs when motion is authored). See [docs/MOTION.md](docs/MOTION.md).
- **Draw the script (v8)**: text explains, art sells. `rk.vec` (SVG construction kit: paths, capsules, stars, blobs, gradients) + `rk.human` (posable figure: 17 joints, your proportions, your pose, your style) are injected into every scene — and the `renderkit_visual_cookbook` MCP tool ships working recipes for figures, rooms, gyms, streets, objects and motion cycles. See [docs/VISUALS.md](docs/VISUALS.md).
- **28-emotion mood layer (v8)**: go_emotions (ONNX int8, keyless, CPU) scores every sentence during prepare; `rk.emotion`, `__rkEmotionHook` and the `--rk-emo-*` CSS vars follow the script's feelings; the arc conditions the AI BGM; `renderkit_emotion_analyze(text)` probes any line live. See [docs/EMOTION.md](docs/EMOTION.md).
- **AI background music (v8)**: `music: {source: "ai"}` composes a deterministic BGM track from the script's own emotion arc (midi-model tv2o-medium, keyless), renders it locally (fluidsynth or the built-in synth), loops it with a crossfade to the exact video length and never blocks a render. See [docs/BGM.md](docs/BGM.md).
- **Sentence sync (v7)**: caption cues are grouped *inside* sentences, and the runtime exposes sentences as first-class events: `rk.sentence` (index, count, text, progress, first/last, deterministic per-sentence `hue`), the `--rk-sentence/--rk-sp/--rk-shue` CSS vars, and `window.__rkSentenceHook`. The visual for sentence *i* stays until sentence *i+1* starts speaking — the picture always matches the script.
- **One visual per sentence, zero code (v7)**: `rk.beatSwap('#panels', {from:'random'})` — or just `data-rk-swap="zoom"` on a container in plain HTML — makes the container's children become one visual per sentence with deterministic enter/exit motion (silent scenes cycle evenly). No agent timing math, ever.
- **Beat sync (v6)**: the engine resolves which caption cue and word is live at every frame and exposes it as `rk.beat` plus `--rk-cue/--rk-beat/--rk-word/--rk-wordp` CSS variables; `window.__rkBeatHook` fires per cue.
- **Audio reactivity (v6)**: prepare analyses the final narration+SFX mix into a 24-band envelope; scenes read `rk.audio.level(t)/bands(t)` or the `--rk-a-*` CSS vars. Deterministic, no bundle, no key.
- **RKFX (v6)**: `rk.easing`, `rk.track` keyframes, `rk.spring`, `rk.noise/fbm/rng`, `rk.hsl/lerpColor`, `rk.v3`, `rk.mat4` (perspective/project), and `rk.rig2d/rig3d` **bone rigs** with `rk.pose` — injected into every scene and graphic stage.
- **Exact 60fps**: a virtual clock freezes real time; `requestAnimationFrame`, timers and CSS animations are seeked deterministically. Two renders are frame-identical. The frame loop does one combined evaluate per frame and skips the compositor wait for non-CSS scenes.
- **Transitions (v8)**: **zero prebuilt looks** — the v7 40-type library is deleted, because presets are a creative ceiling. Every boundary carries code the agent authors: `transition: {duration, html, css, js, data}` **per scene** (this scene's entrance and the previous scene's exit), with agent-owned timing, live `--rk-pin/--rk-pout` progress vars, a rich ctx (`emotion`, `data`, `ease`, deterministic identity reset) and `renderkit_transition_guide()` shipping complete worked transitions to mutate. No transition set = a hard cut, respected. See [docs/TRANSITIONS.md](docs/TRANSITIONS.md).
- **Any aspect ratio**: 1920x1080 horizontal and 1080x1920 vertical (or any even size up to 3840), with code-only visuals and optional URL assets.
- **Code-first visuals**: every demo is pure HTML/CSS/JS. Optional direct image URLs are supported; **no AI image generation anywhere in the pipeline** (removed in v6), and a prompt without a URL renders a deterministic designed fallback.
- **Voice + captions**: local Kokoro ONNX TTS (54 voices, no API key) and faster-whisper word-level captions, styled with your own HTML/CSS (karaoke word highlighting included) plus an optional `captions.js` hook for custom motion.
- **AI sound design + auto sound (v7)**: every effect is generated by Stable Audio 3 Small SFX on CPU through audio.cpp, with no API key, no event-count cap. `sound: {auto: true}` layers the engine's own design on top — a whoosh into every scene boundary, an opening impact and a closing riser, drawn deterministically from curated variant libraries (manual events always win within 0.25s, and a batch reuses the cached variants).
- **Social graphics**: Instagram carousels and single posts, exact 2560x1440 YouTube banners **with the 1546x423 safe crop and a guides preview exported beside them**, 1280x720 thumbnails and transparent logo packs. Every slide is HTML/CSS/JS, rendered by Chromium and published to the Graphics tab.
- **Scalable gallery**: 100 videos per page, pages fetched only while scrolling, **instant hover previews** (tiny `hover.mp4` clips), search, filters, Previous/Next/Up Next navigation, a Graphics section, and **horizontal/vertical dual UI modes** (a wide 16:9 grid or a tall 9:16 feed, persisted per visitor).
- **Parallel backend**: the timeline is split into whole-scene chunks (15s / up to 24) and rendered on GitHub-hosted runners concurrently, then joined and muxed.
- **No auto-cancel, ever (v8)**: every `concurrency:` group in this repo runs with `cancel-in-progress: false` — a new commit never kills a running CI pass, a queued batch or a render; re-submitting a render id only supersedes a pending duplicate. Batch renders and re-renders are safe by construction.
- **URL control**: the public MCP endpoint exposes rendering, status, graphics, SFX, a creative catalog and a storytelling playbook with **7 story archetypes** to any agent. The agent installs nothing: no repo clone, no Python, no Playwright, no Chromium, no model downloads. Everything runs in an isolated GitHub Actions runner.
- **Public gallery**: GitHub Pages shows every video with posters, search, filters, captions and download links.

---

## Repository layout

```
renderkit/
├── renderkit/            Python engine (spec, timeline, assets, audiofx, voice, captions, browser, encode, render, creative, instabox, github, gallery, mcp_server, cli)
├── engine/tests/         60+ unit tests + a deterministic end-to-end render test
├── examples/             ready-to-render projects (discipline, focus, neon noir, code explainer, v6 layers showcase)
├── gallery/              static GitHub Pages gallery (vanilla JS, horizontal + vertical UI, no build step)
├── mcp-worker/          public MCP endpoint on Cloudflare Workers
├── scripts/             repo bootstrap, schema/catalog generators, job pruning
├── docs/                 architecture, spec, story, creative, MCP, Actions, InstaBox, graphics, speed, market
└── .github/workflows/     render (parallel chunks), ci, cleanup, deploy-mcp
```

## Zero-install MCP (no installation)

Give any MCP client the public URL. The agent does not clone the repo, install Python, install Playwright, install Chromium or download models. It sends a project and receives a finished video/gallery URLs; all rendering, voice, captions, SFX and browser work runs in an isolated GitHub Actions runner.

```json
{
  "mcpServers": {
    "renderkit": {
      "url": "https://renderkit-mcp.renderkit-mcp.workers.dev/mcp"
    }
  }
}
```

Agent flow: call `renderkit_storytelling_guide` (7 story archetypes, one per video in a batch) -> `renderkit_creative_catalog` (the v7 layers) -> write script in beats -> build project spec (HTML/CSS/JS scenes, narration, caption style, SFX, `sound: {auto: true}`, per-scene transitions or `type: 'auto'`) -> `renderkit_lint_project` -> `renderkit_validate_spec` -> `renderkit_render_video` (or `renderkit_batch_render` for many) -> poll `renderkit_queue_status`/`renderkit_render_status` -> `renderkit_get_video`. Use `renderkit_create_graphic` for social assets and `renderkit_generate_sfx` for AI sound effects.

## Optional local CLI (not needed for MCP)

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
      "css": ".hero{position:absolute;inset:0;display:grid;place-items:center;background:#05070c;color:#fff;font:800 120px system-ui}"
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
| `CLOUDFLARE_API_TOKEN` | Worker deployment only (v6 removed Workers AI image generation) |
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
- Gallery: `https://renderkit001-del.github.io/renderkit/` (video embedded when ≤10MB, release link otherwise).

### The "GitHub cancelled my old job" problem

GitHub's default `concurrency` group cancels older runs when a newer commit or dispatch arrives, and it also cancels *pending* runs in the same group. Render jobs are long, so this workflow:

- uses a **unique group per render**: `render-${{ render_id }}` (never the workflow-wide default),
- sets **`cancel-in-progress: false`**,
- only a re-submitted *pending* duplicate with the same id can be replaced; a running render is never cancelled,
- keeps CI (`ci.yml`) in its own cancelling group, because superseded test runs have no value.

Details in [docs/ACTIONS.md](docs/ACTIONS.md).

## MCP: control everything from a URL

The public MCP endpoint needs no installation. Add the URL above to any MCP client. For local-only rendering, the stdio server below is optional and requires the local engine; agents using the public URL never need it.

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

The Worker is the zero-install path: it validates, dispatches GitHub Actions, polls status and reads the gallery. No runtime, browser, repo or model is installed on the agent machine.

Tools: `renderkit_render_video`, `renderkit_batch_render` (up to 100 projects), `renderkit_render_status`, `renderkit_queue_status`, `renderkit_cancel_render`, `renderkit_list_videos`, `renderkit_get_video`, `renderkit_create_graphic`, `renderkit_list_graphics`, `renderkit_get_graphic`, `renderkit_generate_sfx`, `renderkit_creative_catalog`, `renderkit_storytelling_guide`, `renderkit_generate_voice` (local MCP only), `renderkit_transcribe`, `renderkit_lint_project`, `renderkit_project_schema`, `renderkit_example`, `renderkit_instabox_upload`, `renderkit_instabox_delete`, `renderkit_instabox_cleanup`, `renderkit_validate_spec`, `renderkit_voices`, `renderkit_gallery_stats`, `renderkit_capabilities`, plus the `gallery://index` resource.

An agent workflow (this is the whole product):

1. Ask the agent for a topic, e.g. *"make a video on how to build discipline"*.
2. The agent calls `renderkit_storytelling_guide` for the beat structure and `renderkit_creative_catalog` for the layers, then writes a script in beats and a project spec: scene HTML/CSS/JS, narration, SFX, custom caption style, a transition, and beat/audio-reactive motion.
3. `renderkit_validate_spec` → `renderkit_render_video` (dispatches the parallel render).
4. `renderkit_render_status` → `renderkit_get_video` → returns the gallery/player/release URLs.

Full tool reference, worker deployment and agent playbook: [docs/MCP.md](docs/MCP.md).
Storytelling: [docs/STORY.md](docs/STORY.md) · Sound design: [docs/SFX.md](docs/SFX.md) · Social graphics: [docs/GRAPHICS.md](docs/GRAPHICS.md) · Creative surface: [docs/CREATIVE.md](docs/CREATIVE.md) · Motion design: [docs/MOTION.md](docs/MOTION.md) · Speed: [docs/SPEED.md](docs/SPEED.md) · Market context: [docs/MARKET.md](docs/MARKET.md)

## Gallery

`gallery/` is a dependency-free static site. `media/index.json` is a small manifest; each `media/pages/0001.json` holds up to 100 videos and the UI fetches pages only while scrolling, so a 100,000-video gallery never loads one giant JSON. Features: tabs for Videos and Graphics, search, orientation and tag filters, sorting, instant `hover.mp4` previews, a **Horizontal/Vertical layout toggle** (wide grid for 16:9, tall feed for 9:16, saved per visitor), responsive cards, modal player with WebVTT captions, SRT download, InstaBox preview links and copy-link deep links (`#v/<id>`, `#g/<id>`).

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
| `youtube_banner` | 2560x1440 | 6MB limit; 1546x423 safe area; `-safe.png` crop + `-guides.png` exported |
| `logo` | 1080x1080 | Transparent PNG, 1-4 variants |

## Sound design

Add `sfx` events to any project (global timeline). **There is no event-count cap** — stack and overlap as many effects as the timeline needs; each effect is cached by prompt/duration/steps/seed, so a large sound design only costs generation time once.

```json
"sfx": [
  {"name": "whoosh", "prompt": "cinematic whoosh", "start": 0.0, "duration": 1.5, "volume": 0.7},
  {"name": "impact", "prompt": "deep boom with sub", "start": 2.5, "duration": 1.2, "volume": 0.9}
]
```

SFX are AI-only: Stable Audio 3 Small SFX runs on CPU through audio.cpp. The 1.68GB open GGUF model and the ~80MB portable runtime download automatically once (no account, no API key) into `~/.cache/renderkit/` and are cached by Actions. See [docs/SFX.md](docs/SFX.md).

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
| Video missing from Pages | The gh-pages copy goes through the Contents API, which times out or rejects blobs over ~40MB. Videos above `MAX_EMBED_MB` (10MB) stay on the release and the gallery links there, so the entry still publishes. |
| Private repo Pages 404 | GitHub Free Pages requires a public repository (or Pro/Team for private). |
| InstaBox upload fails | The API key may be revoked/expired; previews are optional and never block a render. A full `quota_exceeded` plan now reclaims the oldest `renderkit-` sandbox and retries once. Previews also self-delete at TTL on both the Actions and Worker paths. |
| AI SFX fails to start | First run downloads ~1.76GB into `~/.cache/renderkit`; ensure disk/network. The model is ungated and needs no HF token. |
| Image without a url | No AI generation exists in v6: a prompt-only image renders the deterministic designed fallback. Draw the visual in HTML/CSS/JS or supply a direct image url. |
| `renderkit mcp` HTTP 404 | Mount path must match the client URL (`--path /mcp` → `https://host/mcp`). |
| Worker returns `error code: 1010` (403) | Cloudflare's Browser Integrity Check bans the **default stdlib `Python-urllib` User-Agent** on workers.dev. Send any custom UA (`User-Agent: renderkit-agent/1.0`) — `requests`, `httpx`, node, curl and every real MCP client are unaffected. |

## Examples

Two flagships. [`examples/motion-showcase.json`](examples/motion-showcase.json) is the v8.1 motion walkthrough - four scenes, four disciplines: a parallax skyline dolly, kinetic typography, a spring-staggered stat deck and a confetti payoff, every move a declarative `scene.motion` plan. [`examples/boy-home-vs-gym.json`](examples/boy-home-vs-gym.json) is the draw-it flagship - the user's exact scenario drawn end to end: a boy typing in a drawn home room vs curling a dumbbell in a drawn gym, mood palette from the 28-emotion model, AI BGM from the arc, four different authored transitions - now with a **camera personality per scene** (cross-pan hook, warm home push, tense gym push-in with shake, pull-back payoff reveal), kinetic hint titles, ambient particles and figures that breathe, look around, tuck the chin under load and pulse on every spoken word.

| Project | Format | Scenes | What it shows |
| --- | --- | --- | --- |
| `examples/discipline.json` | 1920x1080 | 5 | Cinematic typography, code-only visuals, streak animation, custom captions |
| `examples/focus-vertical.json` | 1080x1920 | 4 | Vertical storytelling, big type, SVG dial, karaoke captions |
| `examples/night-city.json` | 1920x1080 | 4 | Noir stills, typewriter text, monospace captions |
| `examples/code-loop.json` | 1920x1080 | 4 | Typographic code explainer, no images, fast first render |
| `examples/ai-agent-day.json` | 1080x1920 | 4 | AI-agent loop explainer, vertical, violet karaoke captions |
| `examples/sfx-demo.json` | 1920x1080 | 3 | AI-generated SFX mixed under narration |
| `examples/creative-freedom.json` | 1920x1080 | 4 | v5 showcase: custom code-authored shutter transition, stacked AI SFX, uncapped sound design |
| `examples/creative-layers-v6.json` | 1920x1080 | 5 | v6 showcase: beat-synced layouts, audio-reactive glow, RKFX springs/tracks, 2D bone rig, 3D projected cube, custom shutter transition |
| `examples/graphics/*.json` | 1080x1350 / 1280x720 / 2560x1440 / 1080x1080 | 1-3 | Carousel, thumbnail (strong CTR layout), banner (safe-area exports), logo, single post |
| `examples/long/*.json` | 1920x1080 / 1080x1920 | 5-10 | Five ~2-minute code-only videos with transitions and SFX |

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
