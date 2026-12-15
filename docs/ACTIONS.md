# GitHub Actions render backend

## Flow

```
repository_dispatch (render.request)  or  workflow_dispatch
        |
        v
prepare (1 job)
  - checkout main + render-jobs branch
  - pip install, Chromium (cached), models (cached)
  - renderkit prepare -> images, assets, voice, captions, timeline, chunk plan
  - upload "bundle" artifact, output chunk indices
        |
        v
render (matrix: chunk = [0..N-1], max-parallel 8, fail-fast false)
  - download bundle
  - renderkit chunk -> segment-N.mp4
  - upload segment artifact
        |
        v
join
  - download bundle + all segments
  - renderkit join -> video.mp4, poster, captions, report
  - optional InstaBox preview (never blocks)
  - GitHub release (render-<id>)
  - gh-pages gallery update
  - upload final artifact
```

## Concurrency: why old renders were being cancelled

GitHub Actions has a default `concurrency` group only if you define one. A common copy-paste mistake is:

```yaml
concurrency:
  group: ${{ github.workflow }}
  cancel-in-progress: true
```

With that, every new commit or dispatch **cancels the in-progress render**, and even with `cancel-in-progress: false`, GitHub still cancels *older pending runs* in the same group when a newer one is queued. That is the "GitHub auto-cancels my old job" behaviour.

RenderKit fixes it:

```yaml
concurrency:
  group: render-${{ github.event.client_payload.render_id || github.event.inputs.render_id || github.run_id }}
  cancel-in-progress: false
```

- Each render id gets a **unique group**, so independent renders never touch each other.
- Re-submitting the same id only replaces a pending duplicate, never a running render.
- `ci.yml` keeps `cancel-in-progress: true` in its own group because a superseded test run has no value.

## Limits and performance

| Thing | Value |
| --- | --- |
| Public-repo concurrent jobs | 20 (Free plan); matrix capped at 10 |
| Runner | `ubuntu-latest` (4 vCPU, 16 GB) |
| Artifact retention | bundle/segment 1 day, final 7 days |
| Prepare timeout | 35 min |
| Render chunk timeout | 50 min |
| Join timeout | 30 min |
| Chunk size | default 25s / max 16 chunks |
| Cloudflare Workers AI | free tier has a daily neuron quota (10,000); when exhausted, renders continue with abstract fallback art and real images return after the 00:00 UTC reset |

First run downloads Chromium (~170MB), Kokoro (~340MB) and Whisper base.en (~150MB). `actions/cache` restores them for later runs, so subsequent renders skip downloads.

## Secrets and variables

Set with `python scripts/bootstrap.py --repo owner/repo`:

| Name | Kind | Used for |
| --- | --- | --- |
| `CLOUDFLARE_API_TOKEN` | secret | Workers AI image generation |
| `CF_ACCOUNT_ID` | secret | Cloudflare account |
| `INSTABOX_API_KEY` | secret | Preview sandboxes (optional) |
| `GH_PAT` | secret | MCP worker dispatch, job pruning |
| `INSTABOX_TEMPLATE` | variable | `agent-browser` (free plan) |
| `INSTABOX_TTL_HOURS` | variable | `6` |

## Graphics and SFX workflows

`graphics.yml` renders one `GraphicProject` (Instagram carousel/single, YouTube thumbnail/banner, logo) in a single job and publishes it to the Graphics tab. `sfx.yml` generates a sound effect from a prompt and publishes a release asset. Both use the same `render-jobs` spec branch and the same API publisher.

## Manual dispatch

Actions → **render** → Run workflow, with:

- `render_id`: e.g. `discipline-001`
- `project_path`: default `jobs/<render_id>.json`
- `project_branch`: default `render-jobs`
- `max_chunks`: default `8`

## Job specs

`renderkit trigger` and the MCP server commit the spec to `jobs/<render_id>.json` on the `render-jobs` branch, then dispatch with that path. `scripts/cleanup_jobs.py` prunes specs older than 14 days on the daily cleanup workflow.

## Self-hosted runners

Replace `runs-on: ubuntu-latest` with your runner label(s). The workflow only needs Python 3.12, FFmpeg, Chromium (Playwright) and network access to Cloudflare/Hugging Face/GitHub. Chunk jobs are embarrassingly parallel and need no shared state beyond artifacts.


## Cache strategy

Model weights (Kokoro + Whisper) and Chromium are cached separately with stable keys (`renderkit-models-<os>-v1`, `renderkit-chromium-<os>-v1`) so a dependency or version bump does not force a 500MB model download. The cache restore keys fall back to the old combined cache. FFmpeg is installed with a fast apt path and falls back to an apt update only if the preinstalled lists are missing.
