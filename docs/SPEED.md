# Speed

RenderKit is built to keep the agent waiting as little as possible.

## What v4 changes

- **16 parallel chunk jobs** per long video (was 10), with a 16-chunk default plan.
- **JPEG screenshots at quality 95** and **x264 veryfast** are now the defaults; PNG/medium remain available for maximum fidelity.
- **Parallel AI SFX generation** (2 workers by default) in `prepare`; audio.cpp generation is CPU-bound but benefits from two concurrent effects on 4-vCPU Actions runners.
- **Model/runtime caches**: Chromium, Kokoro, Whisper and the 1.68GB Stable Audio SFX model are cached with stable keys; only the first run downloads.
- **Gallery lock** removes 409 retry storms when many join jobs publish at once.
- **Compilation path**: a 10-minute cut of existing long videos can be built with stream-copy concat instead of re-rendering 36,000 frames.

## Observed Actions timings

From `render_ms` in the live gallery:

- 2-minute long-form videos: roughly 200-280s end-to-end including prepare, 16 chunks and join.
- Short 15-30s videos: roughly 4-6min when the model cache was cold; much faster once cached.
- 10-minute compilation: stream copy, ~1s of encode after the inputs exist; the five source films were already rendered.

## Controls

| Setting | Default | Effect |
| --- | --- | --- |
| `render.max_chunks` | 16 | More chunks = more parallel jobs, shorter each. |
| `render.max_chunk_seconds` | 25 | Upper bound before merging chunks. |
| `render.screenshot_format` | jpeg | PNG is slower but lossless. |
| `render.jpeg_quality` | 95 | Lower is faster/smaller. |
| `render.encoder_preset` | veryfast | `ultrafast` is faster, `medium` is smaller. |
| `render.crf` | 20 | Lower = better quality, bigger. |
| `render.maxrate_mbps` | 10 | Cap for Pages-friendly files. |
| `render.sfx_workers` | 2 | Parallel AI SFX generation. |

## Batch scale

10 videos is a normal queue. 100 videos is possible with `renderkit_batch_render`, but Actions concurrency (20 jobs on Free) makes it a long queue: 100 × 16 chunks = 1,600 jobs. Use unique ids, `renderkit_queue_status`, and the no-cancel concurrency groups; expect hours, not minutes. The gallery lock keeps the index consistent.

## Faster still

- Use `max_chunks=20` for a single very long video (16 is the default matrix cap; increase `max-parallel` only on a paid/larger runner plan).
- Keep scenes simple enough for 60fps; heavy WebGL can be the bottleneck, not the encoder.
- Reuse compiled cuts for long-form when the chapters already exist.
- Put models on a self-hosted runner with a persistent cache for repeated 100-video batches.
