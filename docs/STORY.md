# Storytelling playbook

The v5 audit found the real problem with "flat" videos: agents wrote long
narrations and one static animation per scene, so the picture showed the
*previous* sentence while the script had moved on. v6 fixed this at the
engine level (beat sync, audio reactivity), v7 locks it (sentence sync,
`rk.beatSwap`, auto transitions, auto sound design) and this playbook fixes
it at the story level. The `renderkit_storytelling_guide` MCP tool returns
one of **seven archetypes** tuned to a topic, audience and duration.

## The seven archetypes (v7)

| Archetype | Use it for | Shape |
| --- | --- | --- |
| **scroll-stopper** | default short-form | hook -> tension -> insight -> proof -> CTA |
| **listicle** | N tips/tools/mistakes | promise -> item 1..N -> recap |
| **myth-bust** | misconceptions | the myth -> the crack -> the truth -> the fix -> the turn |
| **transformation** | before/after stories | before -> struggle -> the shift -> after -> the lesson |
| **tutorial** | how-tos and walkthroughs | outcome first -> prerequisites -> steps -> gotchas -> your turn |
| **data-story** | numbers-led narratives | the number -> context -> the reveal -> why it matters -> takeaway |
| **mini-doc** | story-driven explainers | cold open -> origin -> conflict -> resolution -> closing thought |

Pick one explicitly or leave `archetype` empty: the guide rotates
deterministically from the topic+audience+duration, so **a 100-video batch
under one branding cycles through all seven structures** while each video
always resolves the same. Every beat of every archetype carries a goal, a
narration recipe, a visual direction (built on the v7 layers) and a sound
direction.

## Narration style

- Short sentences. Concrete nouns. Active voice. **End every sentence with
  . ! or ?** — the v7 sentence layer cuts visual beats at exactly those
  boundaries (common abbreviations like "e.g." do not split).
- Beats of 5-12 words; every sentence earns the next one.
- No preamble ("today we will..."), no filler ("basically", "actually").
- Contrast words carry the story: but, so, yet.
- Read it aloud once; cut every word that does not move the story.

## Visual-beat sync patterns

The picture must change when the sentence changes. In every scene pick at
least one:

1. **beatSwap panels (v7, zero code)** — `<div data-rk-swap="random">` with
   one child per sentence: the engine crossfades them on the exact sentence
   boundaries the narration makes.
2. **Panel swap** — `rk.beatSwap('#panels', {from:'bottom', to:'top'})`; or
   manual `if (rk.sentence.index !== last) swapPanel(...)`.
3. **CSS-only** — `--rk-sentence` drives layout; `--rk-sp` drives motion
   inside a sentence; `hsl(var(--rk-shue) 70% 18%)` recolours the stage per
   sentence.
4. **Word emphasis** — scale the active keyword: `transform: scale(calc(1 + .3 * var(--rk-wordp)))`.
5. **Hook choreography** — `__rkSentenceHook` drops the next card and changes
   the accent hue; `__rkBeatHook` fires per cue for finer ticks.
6. **Audio fillers** — glows, particles and camera drift reacting to
   `rk.audio.bands` keep the frame alive between layout changes.

## Transitions and sound (v8)

- v8 has no transition types: author each boundary's look as code
  (`transition: {duration, html, css, js, data}`) and give the hero
  boundaries a signature move via `scene.transition`. Read
  `ctx.emotion.hue` in the hook so the boundary matches the mood, and vary
  parameters via `data` so a 100-video batch stays fresh.
- `sound: {auto: true}` places whooshes at every scene boundary, an opening
  impact and a closing riser. Add 1-3 manual accents per scene at sentence
  boundaries (sfx volume 0.5-0.8 so narration stays dominant).
- `music: {source: "ai"}` composes the BGM from the script's own emotion arc
  - zero effort, mood-matched, deterministic per project. Pin `music.mood`
  or `music.params` when the brand needs a fixed sound.
- The mix feeds `rk.audio` — let bass move the biggest shapes and highs
  sparkle the small ones.

## Composition

- Keep the bottom ~12% clear for captions.
- Vertical (1080x1920): big type at 7-11% of width, center-weighted.
- Horizontal (1920x1080): rule-of-thirds anchors, alternating density —
  statement, dense layout, whitespace.

## Workflow

1. `renderkit_storytelling_guide` -> the archetype, beats and scene budget
   for this topic (rotate archetypes across a batch).
2. `renderkit_creative_catalog` -> pick the visual/sound layers.
3. Write the script beats first (one visual idea per sentence), then one
   scene per beat group.
4. `renderkit_lint_project` -> `renderkit_render_video` -> `renderkit_get_video`.

See `examples/creative-depth-v7.json` for all of the v7 layers in one
rendered project, and `examples/creative-layers-v6.json` for the v6 set.
