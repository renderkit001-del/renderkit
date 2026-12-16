# Storytelling playbook

The v5 audit found the real problem with "flat" videos: agents wrote long narrations and one static animation per scene, so the picture showed the *previous* sentence while the script had moved on. v6 fixes this at the engine level (beat sync, audio reactivity) and this playbook fixes it at the story level. The `renderkit_storytelling_guide` MCP tool returns this structure tuned to a topic, audience and duration.

## The spine

| Beat | Share of runtime | Goal | Narration | Visual | Sound |
| --- | --- | --- | --- | --- | --- |
| Hook | ~12% | Stop the scroll in 1.5s | One bold claim, no greeting | Kinetic type + bass-reactive glow, `rk.ease('outBack')` | Deep impact at 0.0s |
| Tension | ~18% | Name the pain | 2 sentences: what people get wrong, what it costs | Wrong-way vs reality split; flip panels on `--rk-cue` | Low pulse synced to `--rk-a-bass` |
| Insight | ~20% | The one reframing idea | 1-2 slow, quotable sentences | Center-stage statement, karaoke emphasis via `--rk-wordp` | Music out; single airy hit as the line lands |
| Proof | ~30% | Concrete steps/numbers | 1 sentence per step, 2-4 steps | Numbered cards or a bone-rig diagram building up; swap per beat | Soft tick per `__rkBeatHook` |
| Payoff/CTA | ~20% | Close the loop | Callback + one clear action | Hook visual, resolved; spring end card | Whoosh + final impact |

Scene budget by duration: 30s = 4 scenes, 60s = 5, 2min = 7, 4min = 9, longer = 11+ with ~2-3 short sentences per scene and **one visual idea per sentence**.

## Narration style

- Short sentences. Concrete nouns. Active voice.
- Beats of 5-12 words; every sentence earns the next one.
- No preamble ("today we will..."), no filler ("basically", "actually").
- Contrast words carry the story: but, so, yet.
- Read it aloud once; cut every word that does not move the story.

## Visual-beat sync patterns

The picture must change when the sentence changes. In every scene pick at least one:

1. **Panel swap** — `if (rk.beat.index !== last) swapPanel(rk.beat.index)`; enter with `outCubic`, exit with `inQuad`.
2. **CSS-only** — `--rk-cue` drives layout: `.card:nth-child(1)` activates on `--rk-cue:0`; `--rk-beat` drives motion inside a beat.
3. **Word emphasis** — scale the active keyword: `transform: scale(calc(1 + .3 * var(--rk-wordp)))`.
4. **Beat hook choreography** — `__rkBeatHook` drops the next card, fires a tick SFX, changes the accent hue.
5. **Audio fillers** — glows, particles and camera drift reacting to `rk.audio.bands` keep the frame alive between layout changes.

## Composition

- Keep the bottom ~12% clear for captions.
- Vertical (1080x1920): big type at 7-11% of width, center-weighted.
- Horizontal (1920x1080): rule-of-thirds anchors, alternating density — statement, dense layout, whitespace.

## Sound design

- 1-3 SFX per scene at beat boundaries (whoosh across transitions, impact under the hook, ticks under steps), sfx volume 0.5-0.8 so narration stays dominant.
- Music optional: `volume` 0.10-0.15, `fade_out` 2s.
- The mix feeds `rk.audio` — let bass move the biggest shapes and highs sparkle the small ones.

## Workflow

1. `renderkit_storytelling_guide` -> the spine and scene budget for this topic.
2. `renderkit_creative_catalog` -> pick the visual/sound layers.
3. Write the script beats first, then one scene per beat group.
4. `renderkit_lint_project` -> `renderkit_render_video` -> `renderkit_get_video`.

See `examples/creative-layers-v6.json` for all of the patterns in one rendered project.
