# Sound design and SFX

RenderKit adds sound effects directly to the video timeline. Two providers are supported.

## Procedural (default, zero-key)

`render.sfx_provider = "procedural"` (default) synthesises each effect with deterministic DSP at 24kHz mono:

- **whoosh**: swept band-passed noise with a low rumble
- **impact / boom**: pitch-dropping low end, noise burst, tail
- **riser**: opening filter, rising tone, final transient
- **click / tick**: short high-passed impulse
- **rain / water**: filtered noise with droplet partials
- **wind**: slowly modulated filtered noise
- **drone / ambient**: detuned partials with a slow swell
- **chime / bell**: decaying partials
- **sub drop**: saturated descending sine
- **glitch / digital**: bit-crushed bursts
- **heartbeat / paper / door**: layered physical gestures

The prompt is used to select the synthesis, and a seed makes it reproducible. Effects are cached by prompt/duration/seed. This runs on any CPU runner and is the reason SFX never blocks a render.

## Stable Audio (optional, gated)

Stable Audio Open Small (341M) and Stable Audio 3 Small SFX are available through `stable-audio-tools`, but the weights are **gated on Hugging Face**:

1. Create a Hugging Face token and accept the model license at
   `https://huggingface.co/stabilityai/stable-audio-open-small` (or `stabilityai/stable-audio-3-small-sfx`).
2. Export `HF_TOKEN` where RenderKit runs (local shell, Actions secret, etc.).
3. Set `render.sfx_provider = "stable-audio"` (or per event `provider`), and optionally `render.sfx_model`.

```json
"sfx": [{"name": "whoosh", "prompt": "cinematic whoosh", "duration": 1.5, "provider": "stable-audio"}]
```

Generation uses 8 diffusion steps, ping-pong sampling, 44.1kHz stereo, then converts to the 24kHz narration track. If the token, license or model is unavailable, RenderKit logs a warning and falls back to procedural synthesis.

## Spec

```json
{
  "sfx": [
    {"name": "whoosh", "prompt": "cinematic whoosh", "start": 0.0, "duration": 1.5, "volume": 0.7},
    {"name": "impact", "prompt": "deep boom with sub", "start": 2.5, "duration": 1.2, "volume": 0.9}
  ]
}
```

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `name` | string | required | Unique slug, used for cache. |
| `prompt` | string | required | Sound description. |
| `start` | number | `0` | Seconds on the final timeline. |
| `duration` | number | `2` | 0.25-11s. |
| `volume` | number | `0.8` | 0-1. |
| `provider` | `procedural`, `stable-audio`, `auto` | `auto` | |
| `steps` | int | `8` | Stable Audio steps. |
| `seed` | int | `null` | Reproducibility. |

## CLI / MCP

```bash
renderkit sfx "cinematic whoosh" --duration 1.5 --out whoosh.wav
```

MCP tools:

- `renderkit_generate_sfx(prompt, duration, provider)` — local MCP generates immediately; the public Worker dispatches the `sfx` workflow and returns a release asset URL.
- `renderkit_capabilities()` lists the provider options.

The `sfx.yml` workflow generates an asset and publishes it to a release (`sfx-<id>/<id>.wav`); it does not add audio to an existing video. To place SFX inside a video, put `sfx` events in the project and render it.

## Mixing

Narration is built first at 24kHz. Each SFX file is placed at `start` with its `volume`, summed, and the mix is peak-normalised only if it exceeds 1.0. Music (if any) is mixed later in FFmpeg. SFX therefore sit under the voice in the final AAC track.

## Limitations

- Stable Audio is gated and needs a token; it is not bundled.
- Procedural synthesis is deterministic sound design, not a generative model; it favours cinematic transitions and impacts over dialogue or music.
- Effects are mono at 24kHz to match the narration track; they are encoded to stereo AAC at 48kHz in the final mix.
