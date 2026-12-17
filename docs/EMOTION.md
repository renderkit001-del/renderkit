# The emotion layer (v8): 28 emotions, scored per sentence

## What happens

During `prepare`, every script sentence is scored by the go_emotions model -
[SamLowe/roberta-base-go_emotions](https://huggingface.co/SamLowe/roberta-base-go_emotions),
official **ONNX int8**, running locally on ONNX Runtime (CPU). No API key, no
HF token: the weights are hosted keylessly by the
[coreselfmastery/emotion](https://github.com/coreselfmastery/emotion) model
repository (a GitHub Action publishes them to its `model-v1` release, and
every render pulls them from GitHub's CDN - or falls back to Hugging Face,
both public).

The model assigns **28 independent sigmoid scores** per sentence:

> admiration, amusement, anger, annoyance, approval, caring, confusion,
> curiosity, desire, disappointment, disapproval, disgust, embarrassment,
> excitement, fear, gratitude, grief, joy, love, nervousness, optimism,
> pride, realization, relief, remorse, sadness, surprise, neutral

go_emotions is multi-label: real text feels several things at once, and the
layer never flattens that - the top-k uses per-label thresholds tuned on the
validation split, and the full 28-vector is always available to your code.

## What reaches the scene

The per-sentence moods land in every stage as `INIT.emotions` (aligned 1:1
with `rk.sentence.index` - the same sentence merge the caption layer
performs), and become:

```js
rk.emotion = {
  available: true,          // false when the model could not run (never blocks)
  index: 3,                 // sentence-mood index, follows rk.sentence
  label: 'fear',            // dominant label of THIS sentence
  hue: 265, energy: .8, valence: -.8,
  arc: ['joy', 'joy', 'fear', ...],   // whole-project dominant arc
  score: (label) => 0.91,   // any of the 28 for the current sentence
  top: (k) => [{label, score}, ...],
  model: 'go_emotions-roberta-base-onnx-int8-v1',
};
window.__rkEmotionHook = (i, emo) => { ... };   // fires when the mood changes
```

CSS variables (updated every frame, on `<html>`):

| Var | Meaning |
| --- | --- |
| `--rk-emo` | sentence-mood index |
| `--rk-emo-hue` | base hue of the dominant emotion |
| `--rk-emo-energy` | arousal 0..1 (kinetic the mood feels) |
| `--rk-emo-valence` | positivity -1..1 (warm vs cold direction) |

Zero-code mood-reactive palette:

```css
.stage{background:hsl(var(--rk-emo-hue) calc(28% + var(--rk-emo-energy) * 45%) 12%)}
.glow{opacity:calc(var(--rk-emo-energy) * .8)}
```

## What it drives

- **Palette** - the CSS vars above; transitions can read `ctx.emotion`
- **Pacing helpers** - `--rk-emo-energy` for pulse intensity, beatSwap motion
- **AI BGM** - the dominant arc conditions the music model
  (see [BGM.md](BGM.md)): a joy→fear→relief script gets music that arcs the
  same way
- **Reports** - `meta.json` gains an `emotion` block: `{available, model,
  sentences_scored, dominant_mix, arc}` so every release documents the mood
  it was rendered with

## Fail-soft, by contract

Emotion is a creative driver, never a blocker. If the model can't be fetched
(offline runner, missing package) the layer reports `available: false`, the
scene runtime falls back to the neutral mood and the render proceeds. The
engine logs it; nothing fails.

## Standalone analysis

- **MCP**: `renderkit_emotion_analyze(text)` scores any text live (local MCP
  server; the zero-install Worker documents the contract).
- **Live API**: the model host repo runs one itself -
  `python serve.py` from [coreselfmastery/emotion](https://github.com/coreselfmastery/emotion):
  `POST /v1/emotion {"text": ...}`, `POST /v1/arc {"texts": [...]}`,
  `POST /v1/bgm-hints` - keyless, CPU, milliseconds per sentence.

## The mood table

Every label maps to creative parameters (hue, energy, valence, BGM hints
like tempo/key/instruments/drum kit). It lives in the model repo
(`emotion/labels.py`), so both the emotion API and the RenderKit engine
share one table - change it once, every render follows.
