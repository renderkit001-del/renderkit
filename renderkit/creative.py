"""The v7 creative catalog and storytelling playbook.

Two MCP-facing knowledge tools that give an agent the full creative surface
(with copy-paste code snippets) and a concrete story structure before it
writes a single scene. Pure data - no engine imports - so the MCP worker and
the local server can both serve it cheaply.

v7: the catalog documents the sentence layer (visuals that change exactly when
the script changes sentence), rk.beatSwap (one visual per sentence with zero
timing code), the 40-transition library with per-scene overrides and auto
variety, and the auto sound design. The storytelling guide grew into seven
archetypes so a batch of 100 videos under one branding can still tell 100
structurally different stories.
"""
from __future__ import annotations

import hashlib
from typing import Any


def creative_catalog() -> dict[str, Any]:
    """Every creative layer available in a v7 scene, with working snippets."""
    return {
        "version": "7",
        "principle": (
            "Every frame is the agent's own HTML/CSS/JS rendered by a deterministic "
            "virtual clock at exact 60fps. No templates, no presets, no AI image "
            "generation. All motion must be a function of rk.t / rk.frame."
        ),
        "sentence_sync": {
            "what": (
                "v7: captions cues never cross a sentence boundary, and the runtime "
                "exposes sentences as first-class events. rk.sentence knows which "
                "sentence is being spoken (index, text, progress, hue); "
                "--rk-sentence/--rk-sp/--rk-shue CSS vars follow it, and "
                "__rkSentenceHook fires the moment the script changes topic. The "
                "visual for sentence i stays until sentence i+1 starts speaking - "
                "the picture can never lag behind the script."
            ),
            "js": (
                "rk.sentence // {index, count, text, progress, first, last, hue, "
                "start, end, wordCount}; window.__rkSentenceHook = (i, s) => {...} "
                "fires once per new sentence"
            ),
            "css_vars": (
                "--rk-sentence (index), --rk-sentences (count), --rk-sp (0..1 "
                "through the sentence), --rk-shue (deterministic hue per sentence). "
                "Example: .panel{background:hsl(var(--rk-shue) 70% 18%)} - the "
                "palette recolours itself per sentence"
            ),
            "beat_swap": (
                "rk.beatSwap('#panels', {from:'bottom', to:'top', dur:.55}) - the "
                "container's children become one visual PER SENTENCE with "
                "deterministic enter/exit motion; silent scenes cycle evenly. "
                "Pure HTML: <div data-rk-swap='zoom'>...</div> (or JSON options) "
                "auto-registers on the first frame. Zero timing code, full "
                "sentence-locked visuals."
            ),
        },
        "beat_sync": {
            "what": (
                "The engine knows exactly which caption cue (partial sentence) and "
                "word is being spoken at every frame. Cues are grouped inside "
                "sentences (v7), so --rk-cue boundaries and sentence boundaries "
                "always agree."
            ),
            "js": (
                "if (rk.beat.index !== lastBeat) { lastBeat = rk.beat.index; "
                "panel.dataset.beat = rk.beat.index; } // rk.beat: index, count, "
                "text, word, wordIndex, progress, wordProgress; hooks: "
                "window.__rkBeatHook = (i, beat) => {...} per cue, "
                "window.__rkSentenceHook = (i, s) => {...} per sentence"
            ),
            "css_vars": (
                "--rk-cue (cue index, -1 between), --rk-beat (0..1 progress "
                "through the current cue), --rk-word (active word index), "
                "--rk-wordp (0..1 through the word). Example: "
                ".panel{opacity:calc(.25 + .75 * var(--rk-beat))}"
            ),
        },
        "audio_reactive": {
            "what": (
                "The mixed narration+SFX track is analysed in prepare into a 24-band "
                "envelope; scenes read it as rk.audio.level(t) / rk.audio.bands(t) "
                "(scene-local seconds) or the --rk-a-* CSS variables. Pure visuals: "
                "bass pulses, mid swirls, high frequencies sparkle."
            ),
            "js": (
                "const bass = rk.audio.level(rk.t); const bands = rk.audio.bands(rk.t); "
                "ring.style.transform = `scale(${1 + bass * .35})`;"
            ),
            "css_vars": (
                "--rk-a-level, --rk-a-bass, --rk-a-mid, --rk-a-high (0..1). Example: "
                ".glow{opacity:var(--rk-a-bass)}"
            ),
        },
        "rkfx": {
            "what": (
                "A built-in creative library injected into every scene: no download, "
                "no framework, works with plain DOM/SVG/canvas. Everything is a pure "
                "function of time, so renders stay deterministic."
            ),
            "easing": (
                "rk.ease('outBack', p); rk.easing.outElastic(p) - linear/quad/cubic/quart/"
                "expo/sine/back/elastic/bounce, in/out/inOut"
            ),
            "keyframes": (
                "rk.track([[0, 0], [0.5, 120], [1, 60]], t, 'outCubic') - keyframe tracks; "
                "values may be numbers or arrays (x,y,z); per-segment eases allowed: "
                "rk.track(points, t, ['linear', 'outBack'])"
            ),
            "springs": (
                "rk.spring(t, 0, 1, {frequency: 1.2, damping: .45}) - analytic underdamped "
                "spring, pure function of time"
            ),
            "noise": (
                "rk.noise(x, seed), rk.noise2(x, y, seed), rk.fbm(x, octaves, seed), "
                "rk.rng(seed)() - deterministic value noise and rng for particles/grain"
            ),
            "color": (
                "rk.hsl(210, 80, 55), rk.lerpColor('#0ea5e9', '#f59e0b', p)"
            ),
            "math": (
                "rk.lerp, rk.clamp, rk.smoothstep, rk.map(v, a0, a1, b0, b1)"
            ),
            "math3d": (
                "rk.v3 (vec3 make/add/sub/scale/dot/cross/len/norm), rk.mat4 "
                "(ident/mul/perspective/translate/rotX/rotY/rotZ/apply/project) - column-"
                "major, WebGL convention. Project a 3D point to pixels: "
                "const p = rk.mat4.project([x, y, z], viewProj, rk.project.width, rk.project.height)"
            ),
            "bones": (
                "2D: rk.rig2d([{id:'arm', parent:-1, len:120, rest:20}], {arm: [[0,0],[1,45]]}, t) "
                "returns joints {x, y, angle, tx, ty}; drive DOM with rk.pose(el, joint) "
                "(transform-origin: 0 0). 3D: rk.rig3d([{id:'thigh', parent:-1, len:180, "
                "rest:[0,0,0]}, {id:'shin', parent:'thigh', len:170}], {thigh: [x,y,z], "
                "shin: [[0,0],[.5,60]]}, t) returns {mat, pos, tip}; combine with mat4.project "
                "or use as Three.js bone matrices. Rest angles in degrees; pose entries are "
                "numbers, tracks or {track, ease}."
            ),
        },
        "visual_surfaces": [
            "HTML/CSS: layout, typography, glassmorphism, blend modes, masks, clip-path, gradients, filters",
            "SVG: vector illustration, animated paths, charts, diagrams",
            "Canvas 2D: particles, generative art, data visualization (draw per frame from rk.t)",
            "WebGL/WebGPU: shaders, Three.js, PixiJS - bundle with assets: {{asset:three.min.js}}",
            "Frameworks via assets: GSAP, anime.js, D3, Lottie (anything that animates through rAF works deterministically)",
            "Custom fonts: bundle woff2 as an asset and use @font-face",
            "URL images: images: [{name, url}] + <img src={{img:name}}> (no AI generation; draw the rest in code)",
            "Data-driven: project.data / scene.data reach JS as rk.project.data / rk.data",
        ],
        "motion_rules": [
            "Use rk.t (scene-local seconds) or rk.frame as the clock",
            "requestAnimationFrame/setTimeout/setInterval are virtualized - safe",
            "CSS keyframes are paused and seeked - safe; CSS transitions run on real time - avoid",
            "performance.now() and Date.now() are virtualized - safe",
        ],
        "transitions": {
            "v7_builtins": (
                "40 cinematic built-ins, all with duration/dir/ease/color and a "
                "per-type default: motion (slide, push, whip, lift, roll, swing, "
                "shake, tilt, flip, spin, zoom, dolly, drop, rise), wipes/masks "
                "(wipe, wipe-soft, jam, doors, blinds, venetian, iris, diamond, "
                "luma, ripple, slice), light/fx (flash, strobe, burn, leak, "
                "glitch, rgb, pixel, grain, morph) and 3D (cube, door, page, "
                "card) - plus dip/fade from v5."
            ),
            "per_scene": (
                "scene.transition overrides project.transition for that scene's "
                "entrance (and the previous scene's exit): a video can whoosh "
                "into the demo, glitch into the proof, page-turn into the CTA."
            ),
            "auto_variety": (
                "type 'auto' picks a different cinematic transition for every "
                "boundary, deterministically seeded from the project id (pool: "
                "[...] narrows the draw). Zero effort, endless variety, same "
                "video always renders the same."
            ),
            "custom": (
                "type 'custom' with html/css/js stays fully agent-authored: "
                "--rk-pin/--rk-pout progress and window.__rkTransitionCustom(pin, "
                "pout, sceneEl, overlayEl) every frame. Custom is project-level "
                "only; scene.transition accepts built-ins or 'auto'."
            ),
        },
        "sound": {
            "voice": "Kokoro TTS, 54 voices, local, no API key",
            "sfx": (
                "Unlimited AI SFX events (Stable Audio 3 Small, local model): "
                "sfx: [{name, prompt, start, duration, volume}] - stack and overlap freely; "
                "cached by prompt/duration/steps/seed"
            ),
            "auto_sound_design": (
                "sound: {auto: true, volume: 0.6} - the engine adds a whoosh into "
                "every scene boundary, an opening impact and a closing riser, "
                "drawn deterministically from curated variant libraries. Manual "
                "sfx events always win within 0.25s."
            ),
            "music": "music: {source: url-or-path, volume, fade_in, fade_out}",
            "whisper": "faster-whisper word timestamps drive captions and beat sync",
        },
        "captions": {
            "html": "{{text}} plain or {{words}} karaoke spans (.rk-active marks the spoken word)",
            "hooks": "window.__rkCaptionHook(markup, activeWord) for custom caption motion",
            "style": "captions.css is fully yours; keep the bottom 12% of scenes clear",
        },
        "graphics": {
            "kinds": ["instagram_carousel 1080x1350", "instagram_single 1080x1350",
                      "youtube_thumbnail 1280x720 (2MB limit)", "youtube_banner 2560x1440 "
                      "(6MB limit; engine exports the 1546x423 safe crop + guides)",
                      "logo 1080x1080 transparent"],
        },
        "tips": [
            "One visual per sentence: rk.beatSwap('#panels', {from:'random'}) does it with zero timing code",
            "Recolour per sentence with --rk-shue: hsl(var(--rk-shue) 70% 18%)",
            "Pair every scene boundary with a whoosh (sound: {auto: true} does it for you)",
            "Let transitions vary: type 'auto' or per-scene overrides keep 100 videos under one branding fresh",
            "Bass-reactive glows make narration feel alive even on static layouts",
            "For 3D without WebGL, use rk.rig3d + rk.mat4.project and draw with absolutely positioned divs",
        ],
    }


# ---------------------------------------------------------------------------
# The v7 storytelling archetypes. Each is a full narrative spine the agent
# fills with topic-specific content; a batch under one branding rotates them
# deterministically, so 100 videos tell 100 structurally different stories.
# ---------------------------------------------------------------------------

ARCHETYPES: dict[str, dict[str, Any]] = {
    "scroll-stopper": {
        "name": "The Scroll-Stopper",
        "when": "Default short-form narration: hook -> tension -> insight -> proof -> CTA",
        "beats": [
            {"beat": "hook", "share": 0.12,
             "goal": "Stop the scroll in the first 1.5 seconds with the strongest claim, question or visual",
             "narration": "One bold sentence - no greeting, no 'in this video'",
             "visual": "Full-screen kinetic type; panel 0 of a beatSwap container, --rk-shue palette",
             "sound": "Opening impact (auto sound design) + riser under the last 0.5s"},
            {"beat": "problem / tension", "share": 0.18,
             "goal": "Name the pain or the misconception; make it specific and visual",
             "narration": "2 sentences: what people get wrong, what it costs them",
             "visual": "Split layout: wrong way vs reality; swap panels per sentence",
             "sound": "Low pulse synced to --rk-a-bass"},
            {"beat": "insight / turn", "share": 0.2,
             "goal": "The one idea that reframes everything - the line people quote",
             "narration": "1-2 sentences, slow and clear",
             "visual": "Big center-stage statement, karaoke emphasis with --rk-wordp",
             "sound": "Music drops out; single airy SFX as the line lands"},
            {"beat": "steps / proof", "share": 0.3,
             "goal": "Concrete steps, numbers, or one mini-story that proves the insight",
             "narration": "1 short sentence per step, 2-4 steps",
             "visual": "Numbered cards building up; every sentence swaps the card",
             "sound": "Soft tick on each sentence boundary (__rkSentenceHook)"},
            {"beat": "payoff / CTA", "share": 0.2,
             "goal": "Close the loop: repeat the hook line, then one clear action",
             "narration": "Callback to the hook + a single specific CTA",
             "visual": "Return to the hook visual but resolved; rk.spring end card",
             "sound": "Whoosh on the transition, final impact under the CTA"},
        ],
    },
    "listicle": {
        "name": "The Listicle",
        "when": "N concrete items (tips, tools, mistakes) - the most remixable format for batches",
        "beats": [
            {"beat": "promise", "share": 0.1,
             "goal": "Promise the exact list: '5 habits that...' - numbers hook",
             "narration": "Name the number and the payoff in one sentence",
             "visual": "Stack of numbered chips, count animates in",
             "sound": "Opening impact"},
            {"beat": "item 1..N", "share": 0.7,
             "goal": "Each item: claim -> why it matters -> one concrete detail",
             "narration": "2 sentences per item: the item, then the detail",
             "visual": "One beatSwap panel per item; item number scales with --rk-sp",
             "sound": "Soft tick per item; whoosh every 2-3 items"},
            {"beat": "recap", "share": 0.2,
             "goal": "Show the whole list once, then the single next action",
             "narration": "One sentence recapping, one CTA",
             "visual": "All items laid out, active item glows",
             "sound": "Riser + final impact"},
        ],
    },
    "myth-bust": {
        "name": "The Myth-Bust",
        "when": "Misinformation, cargo-cult habits, 'everyone does X wrong' angles",
        "beats": [
            {"beat": "the myth", "share": 0.15,
             "goal": "State the popular belief as the crowd believes it",
             "narration": "Quote the myth word for word",
             "visual": "Big quote card, 'everybody says' framing",
             "sound": "Murmur-like SFX, unsettling low band"},
            {"beat": "the crack", "share": 0.2,
             "goal": "First doubt: the case that does not fit",
             "narration": "One sentence of evidence that breaks the pattern",
             "visual": "Crack/glitch effect over the quote (glitch transition, grain)",
             "sound": "Reverse whoosh, tape-stop feel"},
            {"beat": "the truth", "share": 0.3,
             "goal": "The real mechanism, explained simply",
             "narration": "2-3 sentences: how it actually works",
             "visual": "Rebuilt diagram piece by piece, one per sentence",
             "sound": "Warm pad, clarity"},
            {"beat": "the fix", "share": 0.2,
             "goal": "What to do instead - concrete steps",
             "narration": "1-2 sentences of instruction",
             "visual": "Before/after split; after side grows with --rk-sp",
             "sound": "Tick per step"},
            {"beat": "the turn", "share": 0.15,
             "goal": "Reframe: the myth contained a real warning",
             "narration": "One memorable closing line",
             "visual": "Myth quote returns, rewritten, struck through",
             "sound": "Impact under the strike-through"},
        ],
    },
    "transformation": {
        "name": "The Transformation",
        "when": "Before/after stories, makeovers, journeys, case studies",
        "beats": [
            {"beat": "before", "share": 0.2,
             "goal": "Make the 'before' visceral and specific",
             "narration": "2 sentences describing the starting point with texture",
             "visual": "Muted palette, desaturated, slow --rk-shue",
             "sound": "Muffled, low-fidelity feel"},
            {"beat": "the struggle", "share": 0.2,
             "goal": "The failed middle: what didn't work",
             "narration": "2 sentences on the wrong turns",
             "visual": "Flicker/glitch accents between attempts",
             "sound": "Ticking, false starts"},
            {"beat": "the shift", "share": 0.2,
             "goal": "The moment it changed - the pivot of the story",
             "narration": "One sentence: what changed",
             "visual": "Colour returns: --rk-shue snaps, saturation rises with --rk-sp",
             "sound": "Riser into a bright impact"},
            {"beat": "after", "share": 0.2,
             "goal": "Show the result in numbers or texture",
             "narration": "2 sentences with concrete outcomes",
             "visual": "Vibrant full palette, confident type",
             "sound": "Warm, open chords"},
            {"beat": "the lesson", "share": 0.2,
             "goal": "What the viewer takes for their own 'before'",
             "narration": "One transferable principle + CTA",
             "visual": "Before/after side by side, lesson on top",
             "sound": "Final impact, riser out"},
        ],
    },
    "tutorial": {
        "name": "The Tutorial",
        "when": "How-to content, tool walkthroughs, recipes, workflows",
        "beats": [
            {"beat": "outcome first", "share": 0.12,
             "goal": "Show the finished result before teaching it",
             "narration": "One sentence: this is what you'll have",
             "visual": "The end state, full fidelity, 'keep this in mind'",
             "sound": "Bright impact"},
            {"beat": "what you need", "share": 0.13,
             "goal": "Prerequisites in one glance",
             "narration": "One sentence listing what's needed",
             "visual": "Checklist card, items pop with --rk-wordp",
             "sound": "Tick per item"},
            {"beat": "steps", "share": 0.55,
             "goal": "Do the thing: numbered steps, one visual idea each",
             "narration": "1-2 sentences per step; verbs first",
             "visual": "Screen-style panels, one per step; cursor/highlight moves per sentence",
             "sound": "UI ticks; whoosh between phases"},
            {"beat": "gotchas", "share": 0.12,
             "goal": "The mistake everyone makes at step N",
             "narration": "One warning sentence",
             "visual": "Warning card, red accent from --rk-shue offset",
             "sound": "Short alarm blip"},
            {"beat": "your turn", "share": 0.08,
             "goal": "Hand it over",
             "narration": "One CTA sentence",
             "visual": "Result again + 'your turn' end card",
             "sound": "Final impact"},
        ],
    },
    "data-story": {
        "name": "The Data Story",
        "when": "Numbers-led narratives, market sizes, benchmarks, surprising stats",
        "beats": [
            {"beat": "the number", "share": 0.15,
             "goal": "Lead with ONE number that means something (not the biggest - the strangest)",
             "narration": "One sentence: the number and why it stings",
             "visual": "Odometer counter animating with --rk-sp, huge type",
             "sound": "Impact as the counter lands"},
            {"beat": "context", "share": 0.2,
             "goal": "Scale it to something the viewer knows",
             "narration": "One comparison sentence",
             "visual": "Bar chart, reference bar grows next to the number",
             "sound": "Riser while the bar fills"},
            {"beat": "the reveal", "share": 0.2,
             "goal": "The hidden trend behind the headline number",
             "narration": "1-2 sentences on what the trend really is",
             "visual": "Chart flips to the real story (beatSwap panel 2)",
             "sound": "Whoosh on the flip"},
            {"beat": "why it matters", "share": 0.25,
             "goal": "Consequence for the viewer",
             "narration": "2 sentences: what it changes for them",
             "visual": "Before/after of the viewer's situation",
             "sound": "Warm mids"},
            {"beat": "the takeaway", "share": 0.2,
             "goal": "One actionable read of the data",
             "narration": "One closing line + CTA",
             "visual": "The number again, now with a caption",
             "sound": "Final impact"},
        ],
    },
    "mini-doc": {
        "name": "The Mini-Doc",
        "when": "Story-driven explainers, history pieces, founder stories, mysteries",
        "beats": [
            {"beat": "cold open", "share": 0.1,
             "goal": "Drop into the middle of the story, no setup",
             "narration": "One in-media-res sentence",
             "visual": "Grain/burn texture, cinematic still, title half-seen",
             "sound": "Distant impact, wind/room tone"},
            {"beat": "chapter 1: origin", "share": 0.22,
             "goal": "How it started - the human detail",
             "narration": "2-3 sentences, past tense, textures",
             "visual": "Archive-style panels, sepia tint, --rk-shue locked warm",
             "sound": "Soft pulse, ticking clock"},
            {"beat": "chapter 2: conflict", "share": 0.22,
             "goal": "The obstacle that seemed unbeatable",
             "narration": "2 sentences raising the stakes",
             "visual": "Desaturated, tighter crops, glitch accents",
             "sound": "Tension riser"},
            {"beat": "chapter 3: resolution", "share": 0.22,
             "goal": "The turn and its cost",
             "narration": "2 sentences on what happened",
             "visual": "Colour returns, wide framing",
             "sound": "Release impact, open pad"},
            {"beat": "closing thought", "share": 0.24,
             "goal": "What it means now - the wider lesson",
             "narration": "1-2 reflective sentences + a question for the viewer",
             "visual": "The opening image, now understood; end card",
             "sound": "Riser out, last impact"},
        ],
    },
}

ARCHETYPE_KEYS: tuple[str, ...] = tuple(ARCHETYPES.keys())


def pick_archetype(topic: str, audience: str, duration_seconds: int, archetype: str = "") -> str:
    """Resolve the archetype: explicit, or deterministic rotation for batches."""
    key = (archetype or "").strip().lower()
    if key in ARCHETYPES:
        return key
    seed_text = f"{topic}|{audience}|{duration_seconds}"
    digest = int(hashlib.sha1(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    return ARCHETYPE_KEYS[digest % len(ARCHETYPE_KEYS)]


def storytelling_guide(
    topic: str = "",
    audience: str = "",
    duration_seconds: int = 0,
    archetype: str = "",
) -> dict[str, Any]:
    """A concrete story spine for a RenderKit video, tuned to topic/audience/duration."""
    topic = (topic or "").strip()
    audience = (audience or "").strip()
    dur = int(duration_seconds or 0)
    chosen = pick_archetype(topic, audience, dur, archetype)

    if dur <= 0:
        dur = 45
    if dur <= 30:
        scenes_target = 4
    elif dur <= 60:
        scenes_target = 5
    elif dur <= 120:
        scenes_target = 7
    elif dur <= 240:
        scenes_target = 9
    else:
        scenes_target = 11
    scene_seconds = max(3.5, round(dur / scenes_target, 1))

    arch = ARCHETYPES[chosen]
    beats = []
    for b in arch["beats"]:
        beats.append(
            {
                "beat": b["beat"],
                "share": b["share"],
                "goal": b["goal"],
                "narration": b["narration"].replace("the topic", topic or "the topic"),
                "visual": b["visual"],
                "sound": b["sound"],
            }
        )

    return {
        "topic": topic or "(unset)",
        "audience": audience or "general",
        "duration_seconds": dur,
        "archetype": chosen,
        "archetype_name": arch["name"],
        "archetype_when": arch["when"],
        "all_archetypes": {k: ARCHETYPES[k]["name"] for k in ARCHETYPE_KEYS},
        "scene_budget": {
            "scenes": scenes_target,
            "seconds_per_scene": scene_seconds,
            "rule": "2-3 short sentences per scene; one visual idea per sentence (beat)",
        },
        "structure": beats,
        "narration_style": [
            "Short sentences. Concrete nouns. Active voice.",
            "Speak in beats of 5-12 words; every sentence earns the next one",
            "No preamble ('today we will...'), no filler ('basically', 'actually')",
            "Contrast words: but, so, yet - they carry the story",
            "Read it aloud once; cut every word that does not move the story",
        ],
        "visual_beat_sync": [
            "One visual per sentence: rk.beatSwap('#panels', {from:'random', to:'top'}) is the zero-code path",
            "Layout changes on --rk-sentence; motion inside a sentence uses --rk-sp progress",
            "Recolour per sentence with --rk-shue (deterministic hue from the sentence text)",
            "Enter elements with rk.ease('outCubic'/'outBack'), exit with 'inQuad'",
            "Audio-reactive layers (glows, scales, particles) fill the gaps between layout changes",
        ],
        "transitions_and_sound": [
            "transitions: use type 'auto' (different cinematic transition per boundary) or per-scene overrides",
            "sound: {auto: true} adds whooshes at every boundary + opening impact + closing riser",
            "1-3 manual SFX per scene at sentence boundaries if you want extra accents; narration stays dominant",
            "Music optional: music.source with volume 0.10-0.15 and fade_out 2s",
        ],
        "composition": [
            "Keep the bottom 12% clear for captions",
            f"{'Vertical 1080x1920: big type (7-11% of width), center-weighted' if audience and 'short' in audience.lower() else '1920x1080: strong left/right rule-of-thirds anchors'}",
            "Contrast beats: full-screen statement, then dense layout, then whitespace",
        ],
        "workflow": [
            "renderkit_storytelling_guide -> write the script beats (one archetype per video in a batch)",
            "renderkit_creative_catalog -> pick the visual/sound layers",
            "renderkit_lint_project -> renderkit_render_video -> renderkit_get_video",
        ],
    }
