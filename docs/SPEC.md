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
| `music` | object | none | Optional background music: a url, a local file, or `source: "ai"` (composed from the script's emotion arc). |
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
| `motion` | object | `null` | **v8.1** declarative motion plan: `{life, camera, elements, text, particles, parallax}` executed by the engine every frame. `{"camera": {"zoom": {"from": 1.12, "to": 1.0, "dur": 3}}, "text": [{"select": "h1", "effect": "flip"}]}` is a full cinematic scene. See [MOTION.md](MOTION.md). |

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

## Transitions (v8: authored code, zero prebuilt looks)

```json
"transition": {"duration": 0.6, "js": "window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => { ... }", "data": {"colors": ["#0ea5e9"]}},
  "scenes": [
    {"id": "b", "transition": {"duration": 0.45, "js": "window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => { ... }"}}
  ]

**v8 removed every prebuilt transition type** (the v7 40-type library, `auto`
and `custom` are gone): a preset library is a creative ceiling. The
transition IS your code now - per scene:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `duration` | number | `0.55` | 0.08-2.0s; the agent owns the timing; clamped to half a scene per side |
| `html` | string | `""` | overlay content injected above the scene (container stays transparent) |
| `css` | string | `""` | overlay styles; reads the live `--rk-pin` / `--rk-pout` vars |
| `js` | string | `""` | defines `window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx)` - called every boundary frame |
| `data` | object | `{}` | free-form params your hook reads via `ctx.data` |

At least one of `html`/`css`/`js` is required. Any v5-v7 `type` value fails
validation with a message pointing here. `project.transition` is the default
for every scene; **`scene.transition`** overrides it for that boundary (this
scene's entrance AND the previous scene's exit), so every break can carry a
different authored look. No transition at all = a hard cut, by design.

`ctx` carries `{pin, pout, entering, scene, duration, data, emotion
({label,hue,energy,valence}), sentence, t, ease, EASE}` - colour your
transition with `hsl(ctx.emotion.hue 70% 55%)`. Full contract + worked
examples: [TRANSITIONS.md](TRANSITIONS.md), `renderkit_transition_guide()`.
A CSS-only wipe (no js needed):

```json
"transition": {
  "duration": 0.55,
  "html": "<div class='wipe'></div>",
  "css": ".wipe{position:absolute;inset:0;background:#05070c;transform:translateX(calc((1 - var(--rk-pin)) * 100%))}"
}
```

With `js` you receive the scene and overlay elements plus the ctx (live
emotion included) and can do anything - glitch, shutter, particle sweeps, 3D
transforms, per-layer timing:

```json
"js": "window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => { ov.style.background = 'hsl(' + ctx.emotion.hue + ' 70% 55%)'; ov.style.opacity = Math.max(1 - pin, pout); };"
```

## AI background music (v8)

```json
"music": {"source": "ai", "volume": 0.5, "mood": "", "seed": null,
          "params": {"tempo": 128, "key": "Am", "instruments": ["Acoustic Grand"], "drum_kit": "TR-808"}}
```

`source: "ai"` composes a deterministic BGM track with the midi-model music
model, conditioned on the script's own emotion arc (or a pinned `mood`, or
manual `params`), rendered locally and looped to the exact video length.
`seed` defaults to a hash of the project id, so the same project always
renders the same track. Fail-soft: without the model the render simply ships
without music. Details: [BGM.md](BGM.md).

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

// v8.1 rk.motion (register-and-forget; the engine applies it every frame)
rk.motion.cam(spec)          // camera: dolly/zoom/rotate tracks + drift + shake
rk.motion.el(sel, spec)      // enter/exit/idle/react choreography on elements
rk.motion.stagger(sel, spec)  // staggered element waves (order/ease/spring)
rk.motion.text(sel, opts)    // kinetic typography (word/char units)
rk.motion.particles(mount, spec) // deterministic dust/embers/snow/confetti/bokeh/sparks
rk.motion.parallax(sel, depth)   // depth layer that rides the camera
rk.motion.clear() / .noFloor() / .state()
window.__rkMotionDiag()      // {items, cam, floor, kinds, camState}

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
