# Project spec reference

A project is one JSON object. Everything with a default can be omitted; the smallest project needs `id`, `title` and one scene with narration.

```json
{
  "id": "my-video",
  "title": "My video",
  "description": "One line about it",
  "tags": ["topic"],
  "width": 1920,
  "height": 1080,
  "fps": 60,
  "voice": { "provider": "kokoro", "voice": "af_heart", "speed": 1.0, "lang": "en-us" },
  "captions": {
    "enabled": true,
    "max_words": 6,
    "max_chars": 42,
    "min_duration": 0.7,
    "gap": 0.04,
    "html": "<div class=\"rk-caption\">{{words}}</div>",
    "css": "#rk-caption-layer{position:absolute;inset:0;pointer-events:none} .rk-caption{...}"
  },
  "music": { "source": "https://example.com/music.mp3", "volume": 0.12, "fade_in": 1.0, "fade_out": 2.0 },
  "assets": [{ "name": "gsap.min.js", "url": "https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js" }],
  "render": { "max_chunk_seconds": 25, "max_chunks": 12, "image_workers": 4 },
  "data": { "any": "json your scene JS can read as rk.project.data" },
  "scenes": []
}
```

## Project

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `id` | string | required | Lowercase slug, 2-64 chars. Used in release tag and gallery URL. |
| `title` | string | required | 1-120 chars. |
| `description` | string | `""` | Up to 500 chars. |
| `tags` | string[] | `[]` | Lowercased, max 12, 24 chars each. |
| `width` / `height` | int | 1920 / 1080 | Even numbers, 256-3840. |
| `fps` | int | `60` | 24, 30, 60 or 120. RenderKit is built around 60. |
| `voice` | object | Kokoro `af_heart` | See Voice. |
| `captions` | object | enabled | See Captions. |
| `music` | object | none | Optional background music. |
| `assets` | object[] | `[]` | Files copied into the bundle (fonts, frameworks). |
| `data` | object | `{}` | Available to scene JS as `rk.project.data`. |
| `render` | object | defaults | Engine knobs. |
| `scenes` | object[] | required | 1-500 scenes, unique ids. |

## Scene

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `id` | string | required | Lowercase slug, unique. |
| `narration` | string | `""` | Spoken text. Empty = silent scene. |
| `duration` | number | derived | Seconds. Required for silent scenes. If set, must fit the narration or it is extended. Up to 3600 (one hour). |
| `lead_in` | number | `0.15` | Silence before narration. |
| `tail` | number | `0.35` | Silence after narration. |
| `audio` | string | `""` | Pre-recorded narration URL/path; overrides TTS. |
| `html` | string | `""` | Any HTML. Tokens below. |
| `css` | string | `""` | Any CSS, inlined into the stage. |
| `js` | string | `""` | Runs at load with `window.rk` and the virtual clock. |
| `images` | object[] | `[]` | Downloaded (`url`) or designed-fallback (`prompt`) images (up to 64 per scene). No AI image generation since v6. |
| `background` | string | `#000000` | Page background. |
| `data` | object | `{}` | Available to scene JS as `rk.data`. |

### Images

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `name` | string | required | Token name, `[A-Za-z0-9_-]{1,64}`, unique per scene. |
| `prompt` | string | `""` | Description seed for the deterministic designed fallback. Required unless `url` is set. This is pure code, not AI generation. |
| `url` | string | `""` | Direct image URL or local path — the real image source. |
| `width` / `height` | int | project size | Even, 64-3840. |

Reference with `{{img:name}}` in HTML, CSS (`url({{img:bg}})`) or JS (`rk.images.bg`).

### Assets

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string | File name in `assets/files/`, 1-80 chars. |
| `url` | string | URL or local path. |

Reference with `{{asset:name}}`, e.g. `<script src="{{asset:gsap.min.js}}">` or `@font-face { src: url({{asset:font.woff2}}) }`.

## Voice

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `provider` | `"kokoro"` or `"none"` | `"kokoro"` | `none` renders silent scenes (duration required). |
| `voice` | string | `af_heart` | Any Kokoro voice: `af_bella`, `am_michael`, `bf_emma`, ... |
| `speed` | number | `1.0` | 0.6-1.6. |
| `lang` | string | `"en-us"` | Kokoro language. |
| `model_dir` | string | `null` | Directory containing `kokoro-v1.0.onnx` + `voices-v1.0.bin`. |

## Captions

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `enabled` | bool | `true` | |
| `max_words` | int | `6` | Max words per cue (1-20). |
| `max_chars` | int | `42` | Max characters per cue (8-200). |
| `min_duration` | number | `0.7` | Minimum cue duration. |
| `gap` | number | `0.04` | Minimum gap between cues. |
| `html` | string | default template | `{{text}}` or `{{words}}`. |
| `css` | string | default style | Full control; `.rk-active` marks the current word. |
| `language` | string | `null` | Whisper language hint. |
| `model` | string | `null` | Whisper model override (e.g. `small.en`). |
| `js` | string | `""` | Optional caption JS. Define `window.__rkCaptionHook(markup, activeWordIndex)` for custom caption motion. |

## Sound effects

```json
"sfx": [
  {"name": "whoosh", "prompt": "cinematic whoosh", "start": 0.0, "duration": 1.5, "volume": 0.7}
]
```

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `name` | string | required | Unique slug. |
| `prompt` | string | required | Sound description. |
| `start` | number | `0` | Seconds on the final timeline (up to 14400). |
| `duration` | number | `2.0` | 0.25-11s per event (model window). |
| `volume` | number | `0.8` | 0-1. |
| `provider` | `"stable-audio"` | `"stable-audio"` | AI-only; model downloads automatically, no HF token. |
| `steps` | int | `8` | Stable Audio diffusion steps. |
| `seed` | int | `null` | Deterministic seed. |

**There is no event-count cap.** Stack and overlap as many effects as the timeline needs; identical prompt/duration/steps/seed combinations are cached, so repeats are free. Chain short events for longer sounds.

## Graphics

A `GraphicProject` is a separate spec for social assets:

```json
{
  "id": "discipline-carousel",
  "title": "Discipline Is a System",
  "kind": "instagram_carousel",
  "slides": [
    {"id": "cover", "html": "<h1>DISCIPLINE IS A SYSTEM</h1>", "css": "..."}
  ]
}
```

| Field | Type | Notes |
| --- | --- | --- |
| `kind` | enum | `instagram_carousel`, `instagram_single`, `youtube_thumbnail`, `youtube_banner`, `logo` |
| `width` / `height` | int | Default per kind; override allowed (even, 256-3840). |
| `transparent` | bool | Logo default true. |
| `slides` | object[] | 1-20 carousel, 1-4 logo, 1 otherwise. |
| `assets` | object[] | Fonts/frameworks copied into the bundle. |
| `render` | object | image_workers, screenshot_format, jpeg_quality. |

`GraphicFrame` has `id`, `html`, `css`, `js`, `images`, `capture_time` (0-30s), `background`, `data`.

## Transitions (v7)

```json
"transition": {"type": "auto", "duration": 0.55},
"scenes": [
  {"id": "a"},
  {"id": "b", "transition": {"type": "whip", "dir": "left", "duration": 0.4}}
]
```

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `type` | string | `"dip"` | `dip`/`fade`/`slide`/`zoom`/`wipe`, any of the **40 v7 cinematic built-ins** (see [TRANSITIONS.md](TRANSITIONS.md)), `"auto"` (deterministic per-boundary variety) or `"custom"`. |
| `duration` | number | `0.6` | 0.1-2.0s. Clamped to half a scene if short. Entrance and exit may use different durations (per-scene transitions). |
| `color` | string | `#000000` | Primary colour (dip base, wipe bar, door panels). |
| `color2` | string | `""` | Secondary tint (burn glow, leak light band). |
| `dir` | `"auto"`, `left/right/up/down/in/out` | `"auto"` | Direction the motion moves toward on exit; `auto` picks deterministically. |
| `ease` / `easeOut` | string | per type | RKFX easing names for the entrance/exit. |
| `soft` | number | `0.5` | 0-1 edge feather (wipe-soft, luma). |
| `amount` | number | `0.5` | 0-1 intensity (glitch, shake, flash, strobe, burn). |
| `pool` | string[] | `[]` | `auto` only: restrict the automatic draw to these built-ins. |
| `html` / `css` / `js` | string | `""` | `custom` only: overlay HTML/CSS/JS authored from scratch (`window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl)` per frame; CSS reads `--rk-pin`/`--rk-pout`). |

`project.transition` is the default for every scene. **`scene.transition`**
overrides it for that scene's entrance — and the previous scene's exit
automatically uses the incoming scene's look, so boundaries compose. With no
per-scene overrides the behaviour is exactly v5/v6. `custom` is
project-level only (one `__rkTransitionCustom` hook per stage page); the
spec rejects `scene.transition.type == "custom"` with a clear message.

### From-scratch transitions (`type: "custom"`)

No preset look is imposed: the transition overlay is your own code. The overlay container is transparent and sits above the captions; only your html/css is painted on top of the scene. The engine publishes `pin` (entrance progress, 0→1) and `pout` (exit progress, 0→1) every frame, both as CSS custom properties on `:root` (`--rk-pin`, `--rk-pout`) and to your JS hook. A CSS-only wipe:

```json
"transition": {
  "type": "custom",
  "duration": 0.5,
  "html": "<div class='wipe'></div>",
  "css": ".wipe{position:absolute;inset:0;background:#05070c;transform:translateX(calc((1 - var(--rk-pin)) * 100%))}"
}
```

With `js` you receive the scene and overlay elements directly and can do anything — glitch, shutter, particle sweeps, 3D transforms, per-layer timing:

```json
"js": "window.__rkTransitionCustom = (pin, pout, scene, overlay) => { overlay.style.opacity = Math.max(1 - pin, pout); };"
```

## Auto sound design (v7)

```json
"sound": {"auto": true, "whoosh": true, "impact": true, "riser": true, "volume": 0.6, "seed": null}
```

With `auto: true` prepare synthesizes the engine's own sound design (whooshes
into every boundary, an opening impact, a closing riser) into the `sfx` list
before anything mixes — same generation, cache and mixing path as manual
events, deterministic per project, and manual events always win within
0.25s. See [SFX.md](SFX.md).

## Render settings

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `max_chunk_seconds` | number | `15` | 5-300. Smaller chunks = more parallel jobs. |
| `max_chunks` | int | `24` | 1-64. Actions runs up to 16 chunks concurrently. |
| `image_workers` | int | `4` | Parallel image downloads. |
| `screenshot_format` | `"png"` or `"jpeg"` | `"jpeg"` | PNG is lossless; JPEG is faster. |
| `jpeg_quality` | int | `95` | 60-100. |
| `encoder_preset` | string | `"veryfast"` | x264 preset. |
| `crf` | int | `20` | 15-30. |
| `maxrate_mbps` | int | `10` | Bitrate cap. |
| `whisper_model` | string | `"base.en"` | Whisper model for captions. |
| `chunk_workers` | int | `null` | 1-8. Opt-in parallel chunk renders on one machine. Default `null` = sequential: re-renders are byte-identical. Parallel trades that for wall time (measured 14% faster render stage on 2 cores). CI renders chunks across isolated runners regardless. |

AI image generation was removed in v6. The only real image source is `images[].url` (direct URL or local path); a prompt without a url renders the deterministic designed fallback, so a render is never blocked. Draw everything else in HTML/CSS/JS.

## Tokens

Available in `html`, `css` and `js`:

| Token | Value |
| --- | --- |
| `{{img:name}}` | Bundle-relative image path |
| `{{asset:name}}` | Bundle-relative file path |
| `{{title}}` | Project title (HTML-escaped) |
| `{{description}}` | Project description (HTML-escaped) |
| `{{project_id}}` | Project id |
| `{{scene_id}}` | Scene id |
| `{{width}}`, `{{height}}`, `{{fps}}` | Project numbers |

## Scene JS API

`window.rk` is updated every frame:

```js
rk.t        // scene-local seconds
rk.frame    // Math.round(t * fps)
rk.fps
rk.duration // scene duration
rk.scene    // scene id
rk.data     // scene.data
rk.project  // { id, title, data }
rk.images   // { name: path }

// v6 beat sync (live, updated every frame)
rk.beat.index        // which caption cue is spoken right now (-1 between cues)
rk.beat.count         // total cues in this scene
rk.beat.text          // the sentence being spoken
rk.beat.word          // the word being spoken
rk.beat.wordIndex     // index of the active word (-1 between words)
rk.beat.progress     // 0..1 progress through the current sentence
rk.beat.wordProgress // 0..1 progress through the current word

// v6 audio reactivity (from the mixed narration + SFX track)
rk.audio.count        // number of frequency bands (0 when no audio)
rk.audio.level(t)     // loudness 0..1 at scene-local seconds t
rk.audio.bands(t)    // array of count values 0..1 (bass..high)

// v6 RKFX (injected into every scene; pure functions of time)
rk.easing / rk.ease(name, p)   // 18 easing curves
rk.track(points, t, ease)      // keyframe tracks; per-segment eases
rk.spring(t, from, to, opts)   // analytic underdamped spring
rk.noise(x, seed) / rk.noise2(x, y, seed) / rk.fbm(x, octaves, seed) / rk.rng(seed)
rk.hsl(h, s, l) / rk.lerpColor(a, b, p) / rk.lerp / rk.clamp / rk.smoothstep / rk.map
rk.v3                           // vec3 make/add/sub/scale/dot/cross/len/norm
rk.mat4                         // ident/mul/perspective/translate/rotX/rotY/rotZ/apply/project
rk.rig2d(bones, pose, t)        // 2D bone rig -> joints {x, y, angle, tx, ty}
rk.rig3d(bones, pose, t)        // 3D bone rig -> {mat, pos, tip, len0}
rk.pose(el, joint)              // apply a 2D joint to a DOM element
```

Every frame the engine also publishes CSS custom properties on `:root`:

| Variable | Value |
| --- | --- |
| `--rk-cue` | index of the cue being spoken (-1 between cues) |
| `--rk-beat` | 0..1 progress through the current sentence |
| `--rk-word` | index of the active word |
| `--rk-wordp` | 0..1 progress through the current word |
| `--rk-a-level` / `--rk-a-bass` / `--rk-a-mid` / `--rk-a-high` | 0..1 audio envelope |

Hooks: `window.__rkBeatHook = (cueIndex, beat) => {}` fires once per new sentence; `window.__rkCaptionHook(markup, activeWord)` and `window.__rkTransitionCustom(pin, pout, scene, overlay)` as before.

Use rAF or CSS animations; both are deterministic under the virtual clock. `setTimeout`/`setInterval` also follow the clock. Avoid CSS transitions for motion.

## Validation rules

- Project and scene ids are lowercase slugs (letters, digits, dashes), max 64 chars.
- Width and height must be even (H.264).
- Scene ids unique; image names unique per scene; asset names unique.
- A scene needs narration with `voice.provider = kokoro`, a pre-recorded `audio`, or an explicit `duration`.
- Images need `prompt` or `url`. Only `url` is a real image in v6; prompt-only renders the designed fallback.
- Music needs a non-empty `source`.
