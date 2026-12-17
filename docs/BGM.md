# AI background music (v8): composed from the script's emotion arc

## The model

`music: {"source": "ai"}` composes a full BGM track with the MIDI event
transformer [SkyTNT/midi-model](https://github.com/SkyTNT/midi-model)
**tv2o-medium** (0.2B parameters, Apache-2.0), official **ONNX** export,
running locally on ONNX Runtime (CPU). No API key, no HF token: the weights +
a GM soundfont are hosted keylessly by the
[coreselfmastery/bgm](https://github.com/coreselfmastery/bgm) model
repository (fetch Action -> `model-v1` release -> GitHub CDN, HF fallback).

The composition is a **pure function of the seed**: the same seed + mood
always produces the same notes, on every machine - a hard requirement for
reproducible renders.

## How the mood is chosen

1. `music.mood` - pin one of the 28 emotion labels (`"joy"`, `"fear"`, ...)
2. `music.params` - full manual control (below)
3. **default**: the script's own emotion arc (the 28-emotion layer scores
   every sentence during the same prepare pass) - tempo follows the
   energy-weighted mean, instruments accumulate from every dominant label,
   and the sampler feel (temperature / event density) follows the arc's
   mid-point emotion

## Spec

```json
"music": {
  "source": "ai",
  "volume": 0.5,
  "fade_in": 1.5, "fade_out": 3.0,
  "mood": "excitement",
  "seed": 7,
  "params": {"tempo": 128, "key": "Am", "time_sig": "4/4",
              "instruments": ["Acoustic Grand", "Electric Bass(finger)"],
              "drum_kit": "TR-808", "temp": 1.0, "top_p": 0.98, "max_events": 320}
}
```

| Field | Meaning |
| --- | --- |
| `source: "ai"` | compose with the model (vs a url/local file as before) |
| `mood` | one of the 28 labels; empty = follow the script's arc |
| `seed` | deterministic composition seed; default: hash of the project id (same project -> same track) |
| `params` | direct model conditioning overrides |

`params.instruments` are GM program names (`"Acoustic Grand"`,
`"Electric Bass(finger)"`, `"Pad 2 (warm)"`, ...), `params.drum_kit` one of
`Standard / Room / Power / Electric / TR-808 / Jazz / Orchestra / none`.

## Rendering + delivery

The model composes MIDI events; the engine renders them to audio (priority:
`fluidsynth` CLI + the GM soundfont for the best sound, then the pyfluidsynth
binding, then a built-in deterministic pure-Python synth so **no render ever
depends on an optional system package**), then loops the track with an
equal-power crossfade and fades out to the exact video length - the BGM is
frame-locked to the timeline. The chosen renderer is reported in
`meta.json -> bgm`, never silent:

```json
"bgm": {"model": "skytnt-midi-model-tv2o-medium-onnx-v1", "renderer": "fluidsynth-cli",
        "seed": 1234, "tempo": 148, "key": "A", "mood_source": "emotion arc",
        "composed_events": 317, "composed_duration_s": 46.2}
```

The model's own `.mid` file is kept beside the WAV during prepare for
inspection and remixing.

## Fail-soft, by contract

Music is a creative layer, never a blocker. If the model cannot run
(offline runner, missing package, disk limits) the render continues without
BGM and `meta.json` says why. AI SFX and the auto sound design are
independent and unaffected.

## Live API + manual usage

The model host repo serves it: `python serve.py` from
[coreselfmastery/bgm](https://github.com/coreselfmastery/bgm) - `POST
/v1/bgm {"emotion": "caring", "seconds": 30, "seed": 3}` returns a WAV (or
JSON with base64 + metadata). Or from Python:

```python
from bgm.pipeline import generate_bgm

generate_bgm(seed=7, emotion="excitement", seconds=45,
             out_wav="bgm.wav", volume=0.9)
```
