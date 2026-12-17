# MCP: control RenderKit from a URL

RenderKit ships an MCP server so any AI agent can create videos end to end. The agent writes the spec (script, HTML/CSS/JS scenes, narration, caption style); the server dispatches the render, tracks it and returns gallery URLs.

## Tools

| Tool | What it does |
| --- | --- |
| `renderkit_render_video(project, render_id?, wait?)` | Validates the spec, commits it to `render-jobs`, dispatches the parallel GitHub Actions render. `wait=true` polls up to 90s (Worker) / 40min (local) and returns gallery URLs. |
| `renderkit_render_status(run_id)` | Run status + per-job status. |
| `renderkit_batch_render(projects)` | Dispatch up to 100 projects, each with a unique concurrency group; a new commit never cancels a running render. |
| `renderkit_queue_status(limit)` | Recent Actions runs for orchestration. |
| `renderkit_cancel_render(run_id)` | Cancel a queued/running render. The Worker's `GH_TOKEN` needs the Actions: write permission; a 403 says so instead of failing silently. |
| `renderkit_lint_project(project)` | Validate against `docs/schema/project.schema.json` (same limits the engine enforces: crf, fps, voices, scene/asset/image budgets, unknown keys — SFX events are uncapped) plus cross-field rules (duplicate ids/names, even dimensions, silent scenes). Every bad field is reported in one pass. |
| `renderkit_project_schema()` | JSON Schema for Project and GraphicProject. |
| `renderkit_example(name)` | Complete example project. |
| `renderkit_creative_catalog()` | The full v8 creative surface with copy-paste snippets. |
| `renderkit_visual_cookbook(topic?)` | Code-drawn visual recipes: figures (standing/walking/lifting/typing), environments (room/gym/street/nature/space), objects, motion cycles, composition rules - the fix for text-only videos. |
| `renderkit_motion_guide()` | The v8.1 motion-design system: `scene.motion` declarative plans (camera, stagger choreography, kinetic typography, particles, parallax) + the `rk.motion` js api + the life floor - full param tables and worked plans. THE fix for cheap-looking animation: motion-design every scene, not just one. |
| `renderkit_transition_guide()` | The v8 authored-transition contract + complete worked transitions to mutate. No prebuilt types exist. |
| `renderkit_emotion_analyze(text)` | Live 28-emotion scoring (local MCP server; the Worker documents the contract - every render scores the script automatically). |
| `renderkit_create_graphic(project, graphic_id?, wait?)` | Render a social graphic pack (carousel, thumbnail, banner, logo). |
| `renderkit_list_graphics()` | Graphics gallery index. |
| `renderkit_get_graphic(graphic_id)` | One graphic pack. |
| `renderkit_generate_sfx(prompt, duration, provider)` | AI SFX with Stable Audio 3 Small SFX; the Worker dispatches an SFX workflow (no local install). |
| `renderkit_instabox_delete(machine_id)` | Delete a preview sandbox. |
| `renderkit_capabilities()` | Describe the pipeline and creative contract. |
| `renderkit_list_videos()` | Full gallery index. |
| `renderkit_get_video(video_id)` | One gallery entry (video, poster, captions, InstaBox). If the entry is missing it falls back to the `render-<id>` release assets, so a finished render stays reachable when the gallery publish failed. |

| `renderkit_generate_voice(text, voice, speed)` | Local Kokoro WAV (Python server only). |
| `renderkit_transcribe(audio_path, model)` | faster-whisper word timestamps (Python server only). |
| `renderkit_instabox_upload(video_path_or_url, title, ttl_hours)` | Temporary public watch sandbox. |
| `renderkit_instabox_cleanup(max_age_hours, dry_run)` | Delete old preview sandboxes. |
| `renderkit_validate_spec(project)` | Structural validation; the render runner runs full Pydantic validation. |
| `renderkit_voices()` | Kokoro voices. |
| `renderkit_gallery_stats()` | Count, runtime, orientation split. |

Resource: `gallery://index` returns the gallery JSON.

## Zero-install public MCP

Add the public URL to any MCP client:

```json
{
  "mcpServers": {
    "renderkit": {
      "url": "https://renderkit-mcp.renderkit-mcp.workers.dev/mcp"
    }
  }
}
```

No clone, Python, Playwright, Chromium or model installation on the agent machine. The Worker validates the spec, dispatches GitHub Actions and polls the result. All rendering, voice, captions, AI SFX and browser work happen in the isolated Actions runner.

## Local MCP (optional, for local rendering)

```json
{
  "mcpServers": {
    "renderkit": { "command": "renderkit", "args": ["mcp", "--stdio"] }
  }
}
```

Requirements: `pip install -e ".[mcp]"`, Chromium for local rendering mode. Set `RENDERKIT_MCP_MODE=local` to render on this machine instead of dispatching to GitHub Actions (default `github`).

## HTTP MCP

```bash
renderkit mcp --http --host 0.0.0.0 --port 8000 --path /mcp --token "$MCP_TOKEN"
```

Streamable HTTP, stateless sessions. Add the URL to any client that supports remote MCP:

```json
{
  "mcpServers": {
    "renderkit": {
      "url": "https://your-host:8000/mcp",
      "headers": { "Authorization": "Bearer $MCP_TOKEN" }
    }
  }
}
```

## Public MCP on Cloudflare Workers

`mcp-worker/` is the same tool surface as a Worker with a Durable Object for sessions. Deploy from the repo:

```bash
cd mcp-worker
npm install
export CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=...
npx wrangler deploy
printf '%s' "$GH_PAT" | npx wrangler secret put GH_TOKEN
printf '%s' "$INSTABOX_API_KEY" | npx wrangler secret put INSTABOX_API_KEY
printf '%s' "$MCP_TOKEN" | npx wrangler secret put MCP_TOKEN
```

The Cloudflare token is only for deploying the Worker itself; the Worker no longer uses Workers AI, so no AI secrets are involved at all.

Endpoint: `https://renderkit-mcp.renderkit-mcp.workers.dev/mcp`.

Agent discovery (v9) - the worker answers plain GETs so no agent has to
guess or read a 404:

- `GET /` and `GET /info` - JSON landing: server, version, the exact
  `mcp_url`, transport, gallery, repo, first tool to call
- `GET /.well-known/mcp.json` - machine-readable MCP discovery document
- `GET /robots.txt` - the worker's own permissive robots (the Cloudflare
  workers.dev content-signal default is replaced; this server WANTS agents)
- `GET /health` - liveness (no upstream calls)
- `GET /gallery` - 302 to the gallery

The deploy workflow does this automatically on pushes to `mcp-worker/**` when the secrets are set. Optional `MCP_TOKEN` secret enables bearer auth; without it the endpoint is public by design, so anyone with the URL can render.

## Agent playbook

System prompt fragment for an agent:

> You make RenderKit videos. Start with `renderkit_storytelling_guide` (topic + duration + archetype) for the script spine, then `renderkit_creative_catalog` + `renderkit_visual_cookbook` for the v8 layers. WRITE the script in beats (2-3 short sentences per scene, each ending in . ! or ?), then build a project JSON: each scene has unique id, narration, HTML/CSS/JS, a caption style, SFX and its OWN authored transition. DRAW the subject - rk.vec + rk.human make any noun visible (a boy, a room, a gym); text-only scenes lose viewers. MOTION-DESIGN every scene - a `scene.motion` camera push/dolly plus staggered entrances plus one particle field (`renderkit_motion_guide` ships worked plans); static cameras are the second viewer-killer, and scenes you leave static get only the engine's subtle life floor. The emotion model scores every sentence: the `--rk-emo-hue/--rk-emo-energy/--rk-emo-valence` vars recolour the stage, transitions read `ctx.emotion`, and `music: {source: 'ai'}` composes BGM from the arc. Make the picture follow the script with zero timing code: `data-rk-swap` / `rk.beatSwap` give one visual per sentence, `rk.audio` drives glows and motion. Author every transition as code (js/html/css per scene - `renderkit_transition_guide` ships worked examples); there are no prebuilt types. Scene time is deterministic: use `rk.t`, rAF or CSS animations; do not rely on real time. Validate with `renderkit_lint_project`, render with `renderkit_render_video`, then poll `renderkit_render_status` and fetch `renderkit_get_video`.

Minimal call (code-only, no AI image generation):

```json
{
  "project": {
    "id": "discipline-101",
    "title": "How to Build Discipline",
    "scenes": [
      {
        "id": "hook",
        "narration": "Discipline is a system, not a feeling.",
        "html": "<div class=\"hero\"><h1>DISCIPLINE IS A SYSTEM</h1></div>",
        "css": ".hero{position:absolute;inset:0;display:grid;place-items:center;background:#05070c;color:#fff;font:800 110px system-ui;opacity:calc(.35 + .65 * var(--rk-beat))}"
      }
    ]
  },
  "wait": true
}
```

## Notes and limits

- **stdlib urllib clients**: Cloudflare's Browser Integrity Check (workers.dev) returns `error code: 1010` for the DEFAULT `Python-urllib` User-Agent. Set any custom UA header (`User-Agent: renderkit-agent/1.0`) — requests/httpx/node/curl and normal MCP clients are unaffected.
- The Worker's `wait=true` caps at 90s (Workers request lifetime); use `renderkit_render_status` for longer renders.
- `generate_voice` and `transcribe` require the local Python server; the Worker returns Kokoro voices but cannot synthesize.
- `renderkit_creative_catalog`, `renderkit_visual_cookbook`, `renderkit_transition_guide` and `renderkit_storytelling_guide` are served by both servers; the Worker fetches `docs/creative-catalog.json`, `docs/visual-cookbook.json`, `docs/transition-guide.json` and `docs/story-playbook.json` from the main branch (all generated by `scripts/gen_catalog.py`).
- Specs are committed to the `render-jobs` branch because dispatch payloads are limited to 64KB.
- Renders need no Cloudflare secrets since v6 removed Workers AI image generation; only the Worker deploy needs `CLOUDFLARE_API_TOKEN`/`CF_ACCOUNT_ID`. Set everything with `scripts/bootstrap.py`.
- The Worker needs `GH_TOKEN` with contents write and actions read/write; the Actions `GITHUB_TOKEN` cannot be reused outside a run.
