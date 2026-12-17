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
| Public-repo concurrent jobs | 20 (Free plan); matrix capped at 16 |
| Runner | `ubuntu-latest` (4 vCPU, 16 GB) |
| Artifact retention | bundle/segment 1 day, final 7 days |
| Prepare timeout | 35 min |
| Render chunk timeout | 50 min |
| Join timeout | 30 min |
| Chunk size | default 25s / max 16 chunks |
| Optional image URLs | demos are code-only; missing URL images fall back to a designed gradient. |

First run downloads Chromium (~170MB), Kokoro (~340MB) and Whisper base.en (~150MB). `actions/cache` restores them for later runs, so subsequent renders skip downloads.

## Secrets and variables

Set with `python scripts/bootstrap.py --repo owner/repo`:

| Name | Kind | Used for |
| --- | --- | --- |
| `CLOUDFLARE_API_TOKEN` | secret | Worker deployment only (no image generation since v6) |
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


## Batch rendering and no-cancellation

`renderkit_batch_render` dispatches up to 100 projects. Each dispatch gets a unique render id, so its concurrency group is unique and a new commit never cancels a running render. `renderkit_queue_status` reports recent runs; `renderkit_cancel_render` cancels one explicitly.

The gallery publish is serialised with `media/.gallery.lock` (2-minute TTL), so 10 or 100 concurrent join jobs update the manifest/pages without 409 races. A 100-video batch is a queueing problem: 20 concurrent jobs, 16 chunks per long video; expect a long queue rather than a failure.

## No auto-cancel guarantee (v8)

No workflow in this repository cancels on a new commit: every
`concurrency:` group runs with `cancel-in-progress: false`. CI passes queue,
render jobs each get their own `render-<id>` group, and a re-submitted
render id only supersedes a *pending duplicate* - a running render is never
cancelled by a new one. Batch renders (100 videos) and re-renders are safe
by construction; the only things that stop a run are its own `timeout` or
an explicit `renderkit_cancel_render`.
