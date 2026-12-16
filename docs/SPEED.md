# Speed

RenderKit v6 keeps the agent waiting as little as possible. Speed changes never touch the creative surface: the same scenes render to identical frames.

## What v6 changes

- **One CDP round trip per frame.** v5 did a separate Python `evaluate` for the clock seek, the caption markup, the active word and the transition; v6 merges them into a single `__rkFrame(t, tc, pin, pout)` call, so the per-frame protocol overhead drops to a third while the exact same work happens in the page.
- **Adaptive compositor wait.** v5 slept 2 ms before *every* capture so seeked CSS animations could commit. v6 detects whether the scene uses CSS animations at all (css/html/js/caption/transition text) and only pays the wait then - canvas/rAF/DOM scenes skip it entirely.
- **Faster chunk defaults.** `max_chunk_seconds` 25 -> 15 and `max_chunks` 16 -> 24: long videos split into smaller pieces, so with 16 concurrent Actions jobs each chunk renders for less time and the wall-clock tail shrinks.
- **URL/fallback images are cached byte-identically** - no re-encoding on cache hits, and no AI generation round trips at all (Cloudflare image generation was removed in v6).
- **Hover previews.** The gallery no longer loads the full 60fps master on card hover; join renders a tiny 480px `hover.mp4` once, and cards start playing in milliseconds.
- **Opt-in parallel local chunks.** `--chunk-workers N` / `render.chunk_workers` renders independent chunks in parallel browsers on one machine. Measured on a 2-core/4GB box (47s 1080p60 showcase, 5 chunks): render stage 225s sequential -> 193s with 2 workers (14% faster). The default stays sequential because byte-identical reruns are part of the v6 contract; under heavy CPU contention Chromium can rasterize a few caption-blur pixels differently, so parallel is a wall-time choice, not a default. CI renders chunks on isolated runners and keeps full parallelism either way.

## Observed Actions timings

From `render_ms` in the live gallery (v5 numbers; v6's loop and chunk plan shave the render stage further):

- 2-minute long-form: roughly 200-280s end-to-end including prepare, 16 chunks and join.
- Short 15-30s videos: roughly 4-6min when the model cache was cold; much faster once cached.
- 10-minute compilation: stream copy, ~1s of encode after the inputs exist.

## Measured local timings (2-core/4GB sandbox, this release)

Per-frame cost is ~74ms at 1920x1080 (virtual-clock seek + JPEG q95 capture + veryfast x264), so:

- 1080p**60**: about 4.4s of render per 1s of video, sequential. The 47.05s showcase (2,823 frames, 5 scenes, 8 AI SFX, Whisper captions) renders end-to-end in ~225s; prepare (Kokoro voice + Whisper + SFX mix) is ~30s of that and is content-cached.
- 1080p**30**: about 2.2s of render per 1s of video. A 19.7s single-scene test rendered in 43s wall.
- With `--chunk-workers 2`: render stage 193s for the showcase (14% faster). More cores scale further; cap is `min(chunks, workers)`.
- 100 x 47s videos at 60fps: ~6h sequential on this 2-core box; ~1-2h via the MCP path depending on queue and cache state, which fans chunks out across Actions runners (16 concurrent) and batches whole videos with `renderkit_batch_render`.

## Controls

| Setting | Default | Effect |
| --- | --- | --- |
| `render.max_chunks` | 24 | More chunks = more parallel jobs, shorter each. |
| `render.max_chunk_seconds` | 15 | Upper bound before merging chunks. |
| `render.screenshot_format` | jpeg | PNG is slower but lossless. |
| `render.jpeg_quality` | 95 | Lower is faster/smaller. |
| `render.encoder_preset` | veryfast | `ultrafast` is faster, `medium` is smaller. |
| `render.crf` | 20 | Lower = better quality, bigger. |
| `render.maxrate_mbps` | 10 | Cap for Pages-friendly files. |
| `render.sfx_workers` | 2 | Parallel AI SFX generation. |
| `render.chunk_workers` | null | Opt-in parallel local chunks; null = sequential (byte-identical reruns). |

## Batch scale

10 videos is a normal queue. 100 videos is possible with `renderkit_batch_render`, but Actions concurrency (20 jobs on Free) makes it a long queue: 100 x 24 chunks = 2,400 jobs. Use unique ids, `renderkit_queue_status`, and the no-cancel concurrency groups; expect hours, not minutes. The gallery lock keeps the index consistent.

## Faster still

- Keep scenes simple enough for 60fps; heavy WebGL can be the bottleneck, not the encoder.
- Reuse compiled cuts for long-form when the chapters already exist.
- Put models on a self-hosted runner with a persistent cache for repeated 100-video batches.
- Prefer canvas/rAF-driven scenes over CSS-keyframe-heavy scenes when every millisecond matters (they skip the compositor settle wait).
