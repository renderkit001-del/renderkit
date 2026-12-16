# Architecture

## One sentence

A project spec becomes a deterministic sequence of Chromium screenshots at 60fps, narrated by Kokoro, captioned by Whisper, encoded by FFmpeg, rendered in parallel on GitHub Actions and published to a static gallery.

## Components

```
examples/project.json
        |
        v
+------------------- prepare (one job) -------------------+
| images      optional URL assets (demos are code-only)       |
| assets      project files (fonts, JS frameworks)         |
| voice       Kokoro v1.0 ONNX -> audio/scenes/*.wav        |
| timeline    scene durations -> exact frame counts         |
| captions    faster-whisper word timestamps -> cues.json   |
| audio       narration placed on a single timeline        |
| chunks      whole scenes grouped into a parallel plan    |
+----------------------------------------------------------+
        |  bundle artifact (project, assets, audio, cues, plan)
        v
+------------------- render (N jobs) ----------------------+
| Chromium loads each scene once                          |
| virtual clock seeks t = frame/fps                       |
| captions burned as HTML overlay                         |
| screenshots -> ffmpeg stdin -> segment.mp4              |
+----------------------------------------------------------+
        |  segment artifacts
        v
+------------------- join --------------------------------+
| concat segments (stream copy)                          |
| mux narration (+ music) at 48kHz AAC                   |
| poster, GIF, VTT/SRT, report, gallery meta              |
| release + gh-pages gallery + optional InstaBox preview  |
+----------------------------------------------------------+
```

## Determinism

Real time is the enemy of reproducible video. RenderKit removes it:

- `performance.now()` and `Date.now()` are replaced by a virtual clock.
- `requestAnimationFrame`, `setTimeout`, `setInterval` are queued and fired while seeking frame by frame.
- CSS animations are paused (`Animation.pause()`) and seeked with `currentTime = t * 1000` at every frame; transitions should be avoided because they run on wall time.
- Each frame is captured at exactly `frame / fps` and written straight into FFmpeg's stdin; nothing depends on screenshot latency.
- Encoding uses fixed parameters, so two renders of the same project produce byte-identical MP4s (verified by the smoke test).

Scene animations should therefore be functions of time. Works with plain CSS keyframes, GSAP, Three.js, canvas/WebGL rAF loops, D3, anime.js, or any framework that animates through rAF/timers.

## Timeline math

```
scene_duration = duration ?? (lead_in + narration_seconds + tail)
frames         = round(scene_duration * fps)
scene_duration = frames / fps            # snapped to exact frames
```

Scene start frames accumulate. Narration is placed at `scene_start + lead_in`. Caption word timestamps come from the generated narration WAV (transcribed at 16kHz), then receive the scene's global offset. If narration is silent or Whisper fails, cue times are distributed linearly across the speech span.

## Chunk plan

`plan_chunks` groups **whole scenes** greedily until `max_chunk_seconds` is exceeded, then merges the smallest neighbours until there are at most `max_chunks`. A scene is never split, so each chunk is independently renderable from t=0 and joining is a plain concat. A single scene longer than `max_chunk_seconds` becomes its own chunk.

Default: 25s per chunk, at most 12 chunks, `max-parallel: 8` in Actions.

## Frame rendering

- Chromium headless shell with `--force-color-profile=srgb`, `--hide-scrollbars`, `--disable-lcd-text`, `--font-render-hinting=none`.
- One browser per chunk, one page per scene, viewport at project resolution.
- `add_init_script` installs the virtual clock before any scene code runs, so even inline `<script>` in scene HTML sees `window.rk`.
- `window.rk` exposes `t`, `frame`, `fps`, `duration`, `scene`, `data`, `project`, `images`.
- Images are preloaded (`img.decode()` + `document.fonts.ready`) before the first frame.
- Captions are an overlay `#rk-caption-layer`; the cue HTML is a pure function of time, and the active word gets `.rk-active` for karaoke styling.

## Encoding

```
ffmpeg -f image2pipe -framerate 60 -i - \
  -c:v libx264 -preset medium -crf 20 -maxrate 10M -bufsize 20M \
  -pix_fmt yuv420p -r 60 -g 120 -movflags +faststart -an segment.mp4
```

Join: concat demuxer with `-c copy` (re-encode fallback), mux `-c:a aac -b:a 192k -ar 48000`, `-t duration`. The join asserts final fps and width.

## Captions

`spec.Captions` controls cue grouping (`max_words`, `max_chars`, `min_duration`, `gap`) and the HTML/CSS used to draw them. `{{text}}` is the escaped cue; `{{words}}` emits `<span class="rk-w" data-s data-e>` for karaoke. Both are escaped; the agent owns the markup and CSS.

## Extension points

- **Images**: add a provider in `assets.PROVIDERS` and its request shape; the fallback chain tries every provider.
- **Voice**: `voice.resolve_scene_audio` handles Kokoro, pre-recorded audio and silence; a new provider is one function.
- **Captions**: replace `captions.transcribe_words` to use a different aligner (e.g. WhisperX) while keeping cue building.
- **Publish**: `gallery.add_video` is the single entry point for a new gallery item.
- **Preview**: `instabox.create_preview` is one call; swap in another sandbox provider.


## Graphics

A `GraphicProject` reuses the same stage builder and image pipeline but renders single slides at platform-exact sizes. Each slide is captured at `capture_time` (CSS animations paused and seeked), written as PNG/JPEG with platform size limits, and previewed as a 60fps MP4 (2s per slide). Carousels are zipped. `graphics.py` publishes packs through the Contents API into `media/graphics/<id>/` and `media/graphics.json`.

## Sound effects

`SfxEvent` entries are generated in `prepare` by Stable Audio 3 Small SFX through the portable audio.cpp CPU runtime. The model (~1.68GB) and runtime are downloaded once into the cache; there is no procedural fallback. Effects are converted to 24kHz mono, cached, mixed into the narration track at their global `start` times, and encoded as AAC 48kHz.

## Scalable index

`media/index.json` is a manifest; `media/pages/0001.json` holds up to 100 entries. `gallery_index.insert_entry` inserts at the front, cascades overflow into later pages, and maintains stats incrementally. The UI loads page 1 and fetches more pages only while scrolling, so a 100k-video gallery does not ship a huge JSON payload.

## Transitions

`Project.transition` adds a full-screen colour overlay for `dip` (and generic motion for `fade`/`slide`/`zoom`/`wipe`). The renderer computes entrance/exit progress (`pin`/`pout`) from the scene-local frame and applies it before capture; the exit ramp reaches full coverage exactly on the scene's final frame so the dip out of one scene meets the dip into the next with no pop. Type `custom` hands the transition to the agent entirely: the overlay container is rendered transparent (no dip colour), the engine only publishes `--rk-pin`/`--rk-pout` CSS custom properties, keeps the container visible and calls `window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl)` when defined. All of it is deterministic.
