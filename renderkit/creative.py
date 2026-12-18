"""The v8 creative catalog, visual cookbook, transition guide and playbook.

Three MCP-facing knowledge tools that give an agent the full creative
surface (with copy-paste code snippets), concrete scene-DRAWING recipes and
the authored-transition contract before it writes a single scene. Pure data
- no engine imports - so the MCP worker and the local server can both serve
it cheaply.

v8: the text-only era is over. The catalog documents the vector kit (rk.vec
- SVG paths, shapes, gradients, noise-warps) and the parametric figure
builder (rk.human on the v6 bone rig) so every script noun can be DRAWN,
the 28-emotion mood layer (rk.emotion + --rk-emo-* driving palette, pace
and music), AI background music (music.source=ai, composed from the
script's emotion arc), and transitions authored as CODE (the v7 prebuilt
library is gone - every boundary look is the agent's own js/html/css).
"""
from __future__ import annotations

import hashlib
from typing import Any


def creative_catalog() -> dict[str, Any]:
    """Every creative layer available in a v8.1 scene, with working snippets."""
    return {
        "version": "8.1",
        "principle": (
            "Every frame is the agent's own HTML/CSS/JS rendered by a deterministic "
            "virtual clock at exact 60fps. No templates, no presets, no AI image "
            "generation. All motion must be a function of rk.t / rk.frame. v8: DRAW "
            "the subject - a script about a boy at home vs the gym must show a boy, "
            "a room, a gym; text cards are the last resort, not the default. v8.1: "
            "MOTION-DESIGN every scene - a camera move plus choreographed "
            "elements plus ambient life; a static camera on a static card is the "
            "second bug (renderkit_motion_guide)."
        ),
        "motion_design": {
            "what": (
                "v8.1: the engine choreographs motion for you. scene.motion = "
                "{life, camera, elements, text, particles, parallax} is a compact "
                "declarative plan executed every frame (no per-frame JS): cinematic "
                "camera (dolly/zoom/rotate/drift/shake keyframed), staggered element "
                "entrances (linear/center/edges/random waves, easings or springs), "
                "kinetic typography (word/char rise/flip/blur/scale/mask), "
                "deterministic particle fields (dust/embers/snow/confetti/bokeh/"
                "sparks) and depth parallax. Same power from scene js via rk.motion."
            ),
            "scene_plan": (
                "scene.motion = {life: 'auto', camera: {zoom: {from: 1.12, to: 1.02, "
                "dur: 3, ease: 'inOutSine'}, drift: {amp: 8}}, elements: [{select: "
                ".card', enter: {from: {y: 80, opacity: 0}, stagger: 0.1, order: "
                "'center', ease: 'outExpo'}}], text: [{select: 'h1', effect: 'rise'}], "
                "particles: [{kind: 'dust', count: 40}], parallax: [{select: '.bg', "
                "depth: 0.4}]}"
            ),
            "js": (
                "rk.motion.cam(spec) / .el(sel, spec) / .stagger(sel, spec) / "
                ".text(sel, opts) / .particles(mount, spec) / .parallax(sel, depth) / "
                ".plan(plan) / .clear() - register once, engine drives every frame. "
                "react:{on:'word'} pulses an element on every spoken word (spring "
                "anticipation-overshoot), idle:{bob,sway,breathe} keeps elements "
                "alive, exit:{to, at} walks elements off before the cut."
            ),
            "life_floor": (
                "A scene with no motion authored anywhere is never allowed to sit "
                "frozen: the engine adds a subtle emotion-aware camera drift + "
                "ambient dust (life:'auto'; 'subtle'/'normal'/'rich' force it, "
                "'off' opts out). The floor never runs when the agent authors "
                "motion - full creative ownership stays intact."
            ),
            "css_vars": (
                "--rk-cam-x / --rk-cam-y / --rk-cam-zoom mirror the live camera "
                "state, so plain CSS can follow the camera"
            ),
        },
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
            "v8_authored": (
                "Zero prebuilt looks: the transition IS code the agent writes. "
                "transition: {duration, html, css, js, data} - js defines "
                "window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx), "
                "called every boundary frame with exact phase progress. ctx "
                "carries {entering, scene, duration, data, emotion, ease, EASE, "
                "sentence, t}. CSS reads --rk-pin/--rk-pout for zero-JS motion."
            ),
            "per_scene": (
                "scene.transition overrides project.transition for that boundary "
                "(both directions) - every scene break can carry a different "
                "authored look. No transition set = a hard cut, by design."
            ),
            "guide": (
                "renderkit_transition_guide() ships the full contract plus complete "
                "worked transitions (luma sweep, shape cascade, glitch slices, 3D "
                "turn, film burn) to compose and mutate - the engine ships no looks."
            ),
        },
        "vec_human": {
            "what": (
                "v8 draws the world instead of typing over it. rk.vec is an SVG "
                "construction kit: paths, rounded rects, capsules (THE limb "
                "primitive), stars, organic noise-warped blobs, wavy lines, "
                "linear/radial gradients - pure builders, zero preset art. "
                "rk.human is a parametric posable biped on the v6 rig2d bones: "
                "17 joints (spine, neck, head, arms with elbows, hands, legs with "
                "knees, feet), proportions and pose fully agent-controlled, "
                "painted with the agent's own style object."
            ),
            "vec_snippet": (
                "const s = rk.vec.svg('#stage');"
                "const g = s.g('room');"
                "rk.vec.add(g, rk.vec.roundRect(200, 300, 520, 320, 18), {fill: '#1e293b'});"
                "rk.vec.add(g, rk.vec.capsule(240, 360, 700, 360, 8), {fill: 'url(#bar)'});"
                "const sun = rk.vec.gradRadial(s, 'sun', [[0, '#fde68a'], [1, '#f59e0b']]);"
                "rk.vec.add(s.g('sky'), rk.vec.blob(960, 220, 130, {seed: 7, wobble: .12}), {fill: sun});"
            ),
            "human_snippet": (
                "const rig = rk.human.rig({height: 520});"
                "const joints = rig.joints({armR: [[0, -20], [1, 55]], foreR: 90}, rk.t, {x: 300, y: 760});"
                "const s = rk.vec.svg('#stage');"
                "rk.human.draw(s, joints, {skin: '#f8e7d8', h: 520, face: true, hair: '#27303f'});"
            ),
            "cookbook": (
                "renderkit_visual_cookbook() returns complete recipes: the boy "
                "figure, home room vs gym environments, objects (dumbbell, "
                "laptop, bed, bench, window, trees...), motion cycles (walking, "
                "lifting reps, typing, breathing) and the full "
                "boy-home-vs-gym worked example."
            ),
        },
        "emotion": {
            "what": (
                "v8: the 28-emotion go_emotions model (SamLowe/roberta-base, "
                "ONNX int8, keyless) scores every script sentence during prepare. "
                "rk.emotion is live in every stage: {available, index, label, "
                "hue, energy, valence, arc, score(label), top(k)} - index follows "
                "the sentence. The mood can drive the palette with zero code."
            ),
            "css_vars": (
                "--rk-emo (sentence-mood index), --rk-emo-hue, --rk-emo-energy, "
                "--rk-emo-valence. Example: .stage{background: "
                "hsl(var(--rk-emo-hue) calc(28% + var(--rk-emo-energy) * 45%) 12%)} "
                "- the whole scene's temperature follows the script's feelings."
            ),
            "hooks": (
                "window.__rkEmotionHook = (i, emo) => {...} fires the moment the "
                "mood changes; rk.emotion.score('fear') / rk.emotion.top(3) read "
                "the full 28-label scores of the current sentence."
            ),
            "labels": (
                "admiration amusement anger annoyance approval caring confusion "
                "curiosity desire disappointment disapproval disgust "
                "embarrassment excitement fear gratitude grief joy love "
                "nervousness optimism pride realization relief remorse sadness "
                "surprise neutral"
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
            "music_ai": (
                "v8: music: {source: 'ai', volume, mood?, seed?, params?} - the "
                "midi-model composes a full BGM track conditioned on the script's "
                "emotion arc (or one pinned mood), deterministically from the "
                "seed, looped + faded to the exact video length. Or keep "
                "source: url-or-path for a custom track."
            ),
            "music_acts": (
                "v9 STORYTELLING: bgm_tracks: [{id, source, scenes?, start?, end?, "
                "mood?, seed?, params?, volume, fade_in, fade_out, crossfade}] - "
                "several BGM tracks, each scoring its own act of the story. List "
                "scenes (the engine derives the window from their boundaries) or "
                "start/end seconds. Each act is composed from ITS OWN dominant "
                "sentence emotion (28-emotion model) or its pinned mood; "
                "crossfade (default 1.5s) blends neighbours with equal-power "
                "curves so the music turns with the story: caring opening -> "
                "fear middle -> pride end. URL tracks work per act too. Example: "
                "bgm_tracks: [{id: 'calm', source: 'ai', scenes: ['s1','s2'], "
                "mood: 'caring'}, {id: 'storm', source: 'ai', scenes: ['s3'], "
                "mood: 'fear', crossfade: 2}, {id: 'win', source: 'ai', "
                "scenes: ['s4'], mood: 'pride'}]"
            ),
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
            "DRAW the subject: a boy, a room, a gym, a phone, a tree - rk.vec + rk.human make any noun visible; text explains, art sells",
            "One visual per sentence: rk.beatSwap('#panels', {from:'random'}) does it with zero timing code",
            "Recolour per sentence with --rk-shue and per MOOD with --rk-emo-hue - the palette follows script and feeling",
            "Author a different transition per boundary (scene.transition) - the guide ships worked code to mutate",
            "Pair every scene boundary with a whoosh (sound: {auto: true} does it for you)",
            "Let music.source='ai' compose the BGM from the script's own emotion arc - zero effort, mood-matched",
            "For stories with a turn, use bgm_tracks (v9): one track per act, each composed from that act's dominant feeling - the music itself tells the story",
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


# ---------------------------------------------------------------------------
# v8: the visual cookbook and the transition guide (MCP-facing tools).
# ---------------------------------------------------------------------------


def visual_cookbook(topic: str = "") -> dict[str, Any]:
    """Complete code-drawn visual recipes: figures, environments, objects, motion.

    Every recipe is working JS for the v8 scene runtime (rk.vec + rk.human +
    RKFX). Nothing here is an engine preset - the agent copies, mutates and
    recombines the code; the look always stays the agent's.
    """
    topic = (topic or "").strip().lower()
    return {
        "version": "8",
        "principle": (
            "Text explains. Art sells. When the script says 'a boy works at "
            "home', the viewer must SEE a boy in a room - not a headline that "
            "says BOY. These recipes draw people, places and things with "
            "rk.vec (SVG construction) and rk.human (posable figure); compose "
            "them freely, restyle every colour and shape."
        ),
        "tool_reference": {
            "vec": (
                "rk.vec.svg(mountSel|el, {w?, h?, id?, style?}) -> {root, defs, g(cls), el(tag, attrs), w, h}; "
                "rk.vec.add(group, d, {fill, stroke, lw, op, dash, tf, cap, join}); "
                "rk.vec.path([['M',x,y],['L',x,y],['C',c1x,c1y,c2x,c2y,x,y],['Q',cx,cy,x,y],"
                "['A',rx,ry,rot,large,sweep,x,y],['Z']]); "
                "rk.vec.roundRect(x,y,w,h,r); rk.vec.capsule(x1,y1,x2,y2,r); rk.vec.poly(pts,close); "
                "rk.vec.star(cx,cy,r1,r2,n,rot); rk.vec.ellipse(cx,cy,rx,ry); "
                "rk.vec.blob(cx,cy,r,{seed,wobble,points}); rk.vec.wavePath(x1,y1,x2,y2,amp,periods,close); "
                "rk.vec.grad(s,'id',[[0,'#a'],[1,'#b',.5]],{x1,y1,x2,y2}); rk.vec.gradRadial(s,'id',stops,{cx,cy,r}); "
                "rk.vec.attrs(el,{k:v})"
            ),
            "human": (
                "const rig = rk.human.rig({height: 520, proportions?}) -> {bones, height, joints(pose, t?, {x,y}), byId}; "
                "pose keys: pelvis spine chest neck head armL armR foreL foreR handL handR "
                "legL legR shinL shinR footL footR - values are degrees | [[t,deg],...] tracks "
                "(angles add to rest; parents compose). rk.human.draw(svgApi, joints, style) paints it: "
                "style {h, skin, hair, face, faceColor, limbR, headR, head:'fill'|'none', front, op} - "
                "head:'none' lets the agent draw their own head. Joints: {x, y, tx, ty, angle}."
            ),
            "framing": (
                "draw once into a group, then transform the group per frame: "
                "g.setAttribute('transform', `translate(${x} ${y}) scale(${k}) rotate(${a} ${cx} ${cy})`) - "
                "camera moves, parallax and idle float all become one line"
            ),
        },
        # ------------------------------------------------------------------ people
        "people": {
            "standing_boy": (
                "// a boy, 520px tall, standing - restyle skin/hair/clothes\n"
                "const s = rk.vec.svg('#stage');\n"
                "const rig = rk.human.rig({height: 520});\n"
                "const j = rig.joints({\n"
                "  armL: 6, armR: -6,                 // slight natural sway\n"
                "  legL: 4, legR: -4,\n"
                "  spine: 2 + Math.sin(rk.t * 1.4) * 1.5,  // breathing idle\n"
                "  head: Math.sin(rk.t * .9) * 2,\n"
                "}, rk.t, {x: 420, y: 940});\n"
                "rk.human.draw(s, j, {skin: '#f2d9c4', h: 520, hair: '#20242e', face: true,\n"
                "                     faceColor: '#20242e', limbR: 13, headR: .062});\n"
                "// tee: capsule over the chest\n"
                "const m = rig.byId(j);\n"
                "// tee along the body axis: pelvis -> shoulder line (chest tip)\n"
                "rk.vec.add(s.g('tee'), rk.vec.capsule(m.pelvis.x - 22, m.pelvis.y - 4, m.chest.tx + 20, m.chest.ty + 2, 34), {fill: '#2563eb'});\n"
                "// shorts on the hips\n"
                "rk.vec.add(s.g('shorts'), rk.vec.capsule(m.pelvis.x - 24, m.pelvis.y - 12, m.pelvis.x + 24, m.pelvis.y + 38, 22), {fill: '#1f2937'});"
            ),
            "walking_cycle": (
                "// walk in place (treadmill look) - swap the phase for a real walk with x offset\n"
                "const s = rk.vec.svg('#stage');\n"
                "const t = rk.t * 2.4;                       // steps per second\n"
                "const sw = Math.sin(t * Math.PI) * 26;      // swing amplitude\n"
                "const rig = rk.human.rig({height: 500});\n"
                "const j = rig.joints({\n"
                "  legL: sw * .8, legR: -sw * .8,\n"
                "  shinL: Math.max(0, Math.sin(t * Math.PI)) * 34,   // heel kicks back\n"
                "  shinR: Math.max(0, -Math.sin(t * Math.PI)) * 34,\n"
                "  armL: -sw * 1.1, armR: sw * 1.1,\n"
                "  foreL: 18, foreR: 18,               // elbows bent forward\n"
                "  spine: 3, chest: 2,\n"
                "}, rk.t, {x: 480, y: 900 + Math.abs(Math.sin(t * Math.PI)) * -7});\n"
                "rk.human.draw(s, j, {skin: '#e8b48f', h: 500, hair: '#14161c', face: true, limbR: 12});"
            ),
            "lifting_reps": (
                "// a rep cycle: curl a dumbbell every ~2s, elbows bend on the lift\n"
                "const s = rk.vec.svg('#stage');\n"
                "const p = (rk.t % 2.2) / 2.2;\n"
                "const lift = Math.sin(p * Math.PI);           // 0 -> 1 -> 0\n"
                "const rig = rk.human.rig({height: 500});\n"
                "const j = rig.joints({\n"
                "  armR: -12 - lift * 58,                     // upper arm raises in front\n"
                "  foreR: -12 - lift * 80,                    // elbow curls up\n"
                "  armL: 6, foreL: -8, spine: 2 - lift * 2,\n"
                "  head: -2 + lift * 3,                      // looks at the bell\n"
                "}, rk.t, {x: 520, y: 920});\n"
                "rk.human.draw(s, j, {skin: '#d9a272', h: 500, hair: '#171a21', face: true, front: true, limbR: 12});\n"
                "const m = rig.byId(j);\n"
                "// the dumbbell rides in the right hand\n"
                "const hx = m.handR.tx, hy = m.handR.ty;\n"
                "rk.vec.add(s.g('bell'), rk.vec.capsule(hx - 34, hy, hx + 34, hy, 9), {fill: '#3f4653'});\n"
                "rk.vec.add(s.g('bell'), rk.vec.roundRect(hx - 44, hy - 20, 22, 40, 8), {fill: '#11151b'});\n"
                "rk.vec.add(s.g('bell'), rk.vec.roundRect(hx + 22, hy - 20, 22, 40, 8), {fill: '#11151b'});"
            ),
            "typing_at_desk": (
                "// seated figure typing - sit = bend legs, fast small arm oscillation\n"
                "const s = rk.vec.svg('#stage');\n"
                "const rig = rk.human.rig({height: 500});\n"
                "const q = Math.sin(rk.t * 9) * 4;            // typing jitter\n"
                "const j = rig.joints({\n"
                "  legL: -95, shinL: 86, legR: -72, shinR: 88, // thighs forward, shins down\n"
                "  armL: -78 + q, armR: -34 - q, foreL: -52, foreR: -48,\n"
                "  spine: 6, chest: -4, head: 6,              // leans toward the keys\n"
                "}, rk.t, {x: 460, y: 760});\n"
                "rk.human.draw(s, j, {skin: '#f0c9a6', h: 500, hair: '#232833', face: true, limbR: 12});\n"
                "// desk + laptop in front of the hands\n"
                "const m = rig.byId(j);\n"
                "rk.vec.add(s.g('desk'), rk.vec.capsule(m.handL.tx - 150, m.handL.ty + 66, m.handR.tx + 190, m.handR.ty + 78, 13), {fill: '#7c5a3e'});\n"
                "rk.vec.add(s.g('desk'), rk.vec.roundRect(m.chest.tx - 74, m.handL.ty - 6, 148, 8, 3), {fill: '#111827'});"
            ),
            "faces_expressive": (
                "// bigger head with mood-driven expression (eyes + mouth follow --rk-emo-valence)\n"
                "const mood = rk.emotion.available ? rk.emotion : {label:'neutral', valence: .2, energy:.4};\n"
                "const cx = 960, cy = 430, r = 190;\n"
                "const g = s.g('face');\n"
                "rk.vec.add(g, rk.vec.ellipse(cx, cy, r, r), {fill: '#f4d7bd'});\n"
                "rk.vec.add(g, rk.vec.ellipse(cx - 66, cy - 24, 14, 20 + mood.energy * 10), {fill: '#22252d'});\n"
                "rk.vec.add(g, rk.vec.ellipse(cx + 66, cy - 24, 14, 20 + mood.energy * 10), {fill: '#22252d'});\n"
                "const smile = 34 * Math.max(-1, Math.min(1, mood.valence));\n"
                "rk.vec.add(g, rk.vec.path([['M', cx - 52, cy + 60], ['Q', cx, cy + 60 + smile, cx + 52, cy + 60]]), {stroke: '#22252d', lw: 7, cap: 'round'});"
            ),
        },
        # ------------------------------------------------------------ environments
        "environments": {
            "home_room": (
                "// a cozy room: warm wall, floor line, window with sky, desk, lamp glow\n"
                "const s = rk.vec.svg('#stage');\n"
                "const wall = rk.vec.grad(s, 'wall', [[0, '#3b2f2a'], [1, '#241c18']]);\n"
                "rk.vec.add(s.g('room'), rk.vec.roundRect(0, 0, 1920, 780, 0), {fill: wall});\n"
                "rk.vec.add(s.g('room'), rk.vec.roundRect(0, 780, 1920, 300, 0), {fill: '#4a3627'});   // floor\n"
                "// window\n"
                "rk.vec.add(s.g('room'), rk.vec.roundRect(250, 190, 360, 330, 10), {fill: '#8ecae6'});\n"
                "rk.vec.add(s.g('room'), rk.vec.roundRect(250, 190, 360, 330, 10), {fill: 'none', stroke: '#20140e', lw: 14});\n"
                "rk.vec.add(s.g('room'), rk.vec.capsule(430, 190, 430, 520, 7), {fill: '#20140e'});\n"
                "rk.vec.add(s.g('room'), rk.vec.blob(340, 280, 46, {seed: 3, wobble: .18}), {fill: '#fff', op: .92});\n"
                "// desk\n"
                "rk.vec.add(s.g('room'), rk.vec.capsule(700, 700, 1250, 710, 18), {fill: '#6d4c33'});\n"
                "rk.vec.add(s.g('room'), rk.vec.capsule(740, 700, 748, 900, 12), {fill: '#533c28'});\n"
                "rk.vec.add(s.g('room'), rk.vec.capsule(1210, 710, 1218, 900, 12), {fill: '#533c28'});\n"
                "// lamp glow\n"
                "const glow = rk.vec.gradRadial(s, 'glow', [[0, 'rgba(255,196,110,.55)'], [1, 'rgba(255,196,110,0)']]);\n"
                "rk.vec.add(s.g('room'), rk.vec.ellipse(1180, 520, 320, 320), {fill: glow});\n"
                "rk.vec.add(s.g('room'), rk.vec.capsule(1180, 320, 1180, 660, 10), {fill: '#cbb08a'});\n"
                "rk.vec.add(s.g('room'), rk.vec.blob(1180, 300, 58, {seed: 9, wobble: .1}), {fill: '#ffcf8f'});"
            ),
            "gym": (
                "// an iron gym: dark rubber floor, mirror wall, rack of dumbbells, bench\n"
                "const s = rk.vec.svg('#stage');\n"
                "rk.vec.add(s.g('gym'), rk.vec.roundRect(0, 0, 1920, 800, 0), {fill: '#101318'});\n"
                "rk.vec.add(s.g('gym'), rk.vec.roundRect(0, 800, 1920, 280, 0), {fill: '#1b1f27'});\n"
                "// mirror wall panel\n"
                "rk.vec.add(s.g('gym'), rk.vec.roundRect(60, 120, 700, 620, 8), {fill: '#263140'});\n"
                "rk.vec.add(s.g('gym'), rk.vec.capsule(90, 430, 730, 430, 3), {fill: 'rgba(160,220,255,.10)'});\n"
                "// dumbbell rack (3 rows)\n"
                "for (let r = 0; r < 3; r++) {\n"
                "  const y = 560 + r * 70;\n"
                "  rk.vec.add(s.g('gym'), rk.vec.capsule(900, y, 1560, y, 8), {fill: '#2e3440'});\n"
                "  for (let k = 0; k < 4; k++) {\n"
                "    const x = 960 + k * 150;\n"
                "    rk.vec.add(s.g('gym'), rk.vec.roundRect(x - 46, y - 30, 26, 60, 8), {fill: '#05070a'});\n"
                "    rk.vec.add(s.g('gym'), rk.vec.roundRect(x + 20, y - 30, 26, 60, 8), {fill: '#05070a'});\n"
                "  }\n"
                "}\n"
                "// bench\n"
                "rk.vec.add(s.g('gym'), rk.vec.capsule(300, 880, 780, 890, 22), {fill: '#3a2f28'});\n"
                "rk.vec.add(s.g('gym'), rk.vec.capsule(340, 890, 348, 1000, 11), {fill: '#20262f'});\n"
                "rk.vec.add(s.g('gym'), rk.vec.capsule(740, 890, 748, 1000, 11), {fill: '#20262f'});\n"
                "// motivational light strip pulsing with narration bass\n"
                "const bass = rk.audio.level(rk.t);\n"
                "rk.vec.add(s.g('gym'), rk.vec.capsule(120, 90, 1800, 96, 6), {fill: '#22d3ee', op: .35 + bass * .6});"
            ),
            "outdoor_street": (
                "// sky, sun, ground, silhouetted buildings with window grids\n"
                "const s = rk.vec.svg('#stage');\n"
                "const sky = rk.vec.grad(s, 'sky', [[0, '#0f172a'], [1, '#334155']]);\n"
                "rk.vec.add(s.g('sky'), rk.vec.roundRect(0, 0, 1920, 860, 0), {fill: sky});\n"
                "const sun = rk.vec.gradRadial(s, 'sun', [[0, '#fde68a'], [1, '#f59e0b00']]);\n"
                "rk.vec.add(s.g('sky'), rk.vec.ellipse(1520, 240, 260, 260), {fill: sun});\n"
                "for (let i = 0; i < 7; i++) {\n"
                "  const w = 150 + (i * 97) % 220, h = 320 + ((i * 173) % 460);\n"
                "  const x = i * 285 - 60;\n"
                "  rk.vec.add(s.g('city'), rk.vec.roundRect(x, 860 - h, w, h, 4), {fill: '#0b1120'});\n"
                "  for (let r = 0; r < Math.floor(h / 70); r++)\n"
                "    for (let c = 0; c < Math.floor(w / 52); c++)\n"
                "      if (rk.hash(i * 31 + r * 7 + c, 5) > .45)\n"
                "        rk.vec.add(s.g('city'), rk.vec.roundRect(x + 20 + c * 52, 860 - h + 24 + r * 70, 24, 34, 3), {fill: '#fbbf24', op: .5 + rk.hash(i + r + c, 3) * .5});\n"
                "}\n"
                "rk.vec.add(s.g('ground'), rk.vec.roundRect(0, 860, 1920, 220, 0), {fill: '#111827'});\n"
                "for (let k = 0; k < 5; k++)\n"
                "  rk.vec.add(s.g('ground'), rk.vec.capsule(-100 + k * 480, 930, 340 + k * 480, 930, 2), {fill: '#1f2937'});"
            ),
            "nature": (
                "// rolling hills + trees + drifting clouds (parallax with rk.t)\n"
                "const s = rk.vec.svg('#stage');\n"
                "const sky = rk.vec.grad(s, 'sky', [[0, '#bfe3ff'], [1, '#e8f4ff']]);\n"
                "rk.vec.add(s.g('bg'), rk.vec.roundRect(0, 0, 1920, 1080, 0), {fill: sky});\n"
                "for (let i = 0; i < 4; i++) {\n"
                "  const y = 520 + i * 150;\n"
                "  const ops = [['M', -100, y + 300]];\n"
                "  for (let x = -100; x <= 2020; x += 160)\n"
                "    ops.push(['Q', x + 80, y + rk.noise(i * 10 + x * .01, i) * 90, x + 160, y + 300]);\n"
                "  const hill = document.createElementNS('http://www.w3.org/2000/svg', 'path');\n"
                "  hill.setAttribute('d', rk.vec.path(ops) + 'L2020 1080L0 1080Z');\n"
                "  hill.setAttribute('fill', rk.hsl(120 - i * 8, 42, 18 + i * 6));\n"
                "  s.g('hills').appendChild(hill);\n"
                "}\n"
                "for (let c = 0; c < 5; c++) {\n"
                "  const cx = ((rk.t * (8 + c * 5) + c * 420) % 2320) - 200;\n"
                "  rk.vec.add(s.g('clouds'), rk.vec.blob(cx, 130 + c * 66, 64 + c * 10, {seed: c + 1, wobble: .16}), {fill: '#fff', op: .85});\n"
                "}\n"
                "// a tree: trunk capsule + 3 noise blobs\n"
                "const tx = 300;\n"
                "rk.vec.add(s.g('tree'), rk.vec.capsule(tx, 980, tx, 700, 16), {fill: '#4a3524'});\n"
                "rk.vec.add(s.g('tree'), rk.vec.blob(tx, 640, 110, {seed: 4, wobble: .22}), {fill: '#2f6b3a'});\n"
                "rk.vec.add(s.g('tree'), rk.vec.blob(tx + 70, 700, 78, {seed: 8, wobble: .2}), {fill: '#3b7f47'});\n"
                "rk.vec.add(s.g('tree'), rk.vec.blob(tx - 66, 712, 70, {seed: 12, wobble: .2}), {fill: '#295c33'});"
            ),
            "space": (
                "// starfield + planet + drifting nebula gradients\n"
                "const s = rk.vec.svg('#stage');\n"
                "const neb = rk.vec.gradRadial(s, 'neb', [[0, 'rgba(129,140,248,.5)'], [1, 'rgba(129,140,248,0)']]);\n"
                "rk.vec.add(s.g('space'), rk.vec.roundRect(0, 0, 1920, 1080, 0), {fill: '#04060f'});\n"
                "rk.vec.add(s.g('space'), rk.vec.ellipse(1300, 380, 700, 700), {fill: neb});\n"
                "for (let i = 0; i < 180; i++) {\n"
                "  const x = rk.hash(i, 1) * 1920, y = rk.hash(i, 2) * 1080;\n"
                "  const tw = .35 + .65 * Math.abs(Math.sin(rk.t * (1 + rk.hash(i, 3) * 2) + i));\n"
                "  rk.vec.add(s.g('stars'), rk.vec.ellipse(x, y, 1.4 + rk.hash(i, 4) * 1.8, 1.4 + rk.hash(i, 4) * 1.8), {fill: '#fff', op: tw});\n"
                "}\n"
                "const planet = rk.vec.gradRadial(s, 'pl', [[0, '#93c5fd'], [.7, '#4c1d95'], [1, '#160f30']]);\n"
                "rk.vec.add(s.g('space'), rk.vec.ellipse(620, 640, 300, 300), {fill: planet});\n"
                "rk.vec.add(s.g('space'), rk.vec.ellipse(620, 640, 400, 90), {fill: 'none', stroke: '#c4b5fd', lw: 8, op: .6});"
            ),
        },
        # ---------------------------------------------------------------- objects
        "objects": {
            "dumbbell": (
                "const s = rk.vec.svg('#stage');\n"
                "const bell = (x, y, k) => {\n"
                "  const g = s.g('bell');\n"
                "  rk.vec.add(g, rk.vec.capsule(x - 46 * k, y, x + 46 * k, y, 8 * k), {fill: '#8b93a1'});\n"
                "  rk.vec.add(g, rk.vec.roundRect(x - 58 * k, y - 26 * k, 22 * k, 52 * k, 8 * k), {fill: '#0d1117'});\n"
                "  rk.vec.add(g, rk.vec.roundRect(x + 36 * k, y - 26 * k, 22 * k, 52 * k, 8 * k), {fill: '#0d1117'});\n"
                "};\n"
                "bell(1180, 720, 1.6);"
            ),
            "phone": (
                "const s = rk.vec.svg('#stage');\n"
                "const g = s.g('phone');\n"
                "rk.vec.add(g, rk.vec.roundRect(860, 320, 200, 400, 34), {fill: '#0b1220'});\n"
                "rk.vec.add(g, rk.vec.roundRect(872, 344, 176, 352, 24), {fill: rk.vec.grad(s, 'scr', [[0, '#38bdf8'], [1, '#6366f1']])});\n"
                "rk.vec.add(g, rk.vec.capsule(950, 700, 960, 706, 5), {fill: '#334155'});"
            ),
            "laptop": (
                "const s = rk.vec.svg('#stage');\n"
                "const g = s.g('laptop');\n"
                "rk.vec.add(g, rk.vec.roundRect(700, 620, 420, 26, 10), {fill: '#9aa4b2'});\n"
                "rk.vec.add(g, rk.vec.roundRect(720, 470, 380, 152, 12), {fill: '#111827'});\n"
                "rk.vec.add(g, rk.vec.roundRect(736, 486, 348, 120, 8), {fill: '#0ea5e9', op: .8});\n"
                "rk.vec.add(g, rk.vec.capsule(760, 540, 1020, 548, 3), {fill: '#075985', op: .5});"
            ),
            "bed": (
                "const s = rk.vec.svg('#stage');\n"
                "const g = s.g('bed');\n"
                "rk.vec.add(g, rk.vec.capsule(560, 860, 1360, 870, 40), {fill: '#b45309'});\n"
                "rk.vec.add(g, rk.vec.capsule(600, 800, 1320, 812, 30), {fill: '#f8fafc'});\n"
                "rk.vec.add(g, rk.vec.roundRect(540, 700, 210, 120, 26), {fill: '#e2e8f0'});\n"
                "rk.vec.add(g, rk.vec.capsule(580, 880, 588, 960, 11), {fill: '#7c2d12'});\n"
                "rk.vec.add(g, rk.vec.capsule(1340, 880, 1348, 960, 11), {fill: '#7c2d12'});"
            ),
            "house": (
                "const s = rk.vec.svg('#stage');\n"
                "const g = s.g('house');\n"
                "rk.vec.add(g, rk.vec.roundRect(700, 600, 520, 360, 6), {fill: '#e7d7c5'});\n"
                "rk.vec.add(g, rk.vec.poly([[640, 600], [960, 380], [1280, 600]], true), {fill: '#b91c1c'});\n"
                "rk.vec.add(g, rk.vec.roundRect(790, 760, 120, 200, 8), {fill: '#7c4a21'});\n"
                "rk.vec.add(g, rk.vec.roundRect(1060, 700, 110, 110, 8), {fill: '#93c5fd'});\n"
                "rk.vec.add(g, rk.vec.roundRect(860, 690, 110, 110, 8), {fill: '#93c5fd'});\n"
                "rk.vec.add(g, rk.vec.capsule(960, 360, 960, 285, 7), {fill: '#57534e'});"
            ),
        },
        # ----------------------------------------------------------------- motion
        "motion": {
            "idle_breathing": "spine: 2 + Math.sin(rk.t * 1.4) * 1.6, chest: Math.sin(rk.t * 1.4) * 1.2",
            "camera_push": (
                "cam.setAttribute('transform', `scale(${1 + rk.ease('outCubic', Math.min(1, rk.t / 1.2)) * .12}) translate(${(1 - rk.ease('outCubic', Math.min(1, rk.t / 1.2))) * 60} 0)`);"
            ),
            "parallax": (
                "far.setAttribute('transform', `translate(${rk.sentence.index * -14} 0)`);\n"
                "near.setAttribute('transform', `translate(${rk.sentence.index * -42} 0)`);"
            ),
            "float": (
                "el.setAttribute('transform', `translate(0 ${Math.sin(rk.t * 2 + 1) * 14})`);"
            ),
        },
        # ------------------------------------------------------- flagship example
        "worked_example": (
            "The flagship: 'a boy works at home vs the gym' - two scenes, each "
            "drawing the boy IN the environment (room+desk+typing vs "
            "gym+bench+dumbbell+reps), mood palettes following --rk-emo-hue, "
            "authored transitions between them. Get the full JSON with "
            "renderkit_example(name='boy-home-vs-gym')."
        ),
        "composition_rules": [
            "Ground figures: the pelvis y is the hip height; feet should land on your floor line",
            "Scale the figure against the environment (~520px in a 1080p stage reads as half-body shot)",
            "One light source: one warm gradient (lamp/sun/nebula) per scene, everything else cooler",
            "Silhouettes read best at speed: dark fills + bright rims for the far background",
            "Animate cheap: redraw joints per frame into the same group (clear + human.draw) or transform cached groups",
            "Match the drawing temperature to the emotion: --rk-emo-hue drives hue, --rk-emo-energy drives glow/pulse intensity",
        ],
    }


def transition_guide() -> dict[str, Any]:
    """The v8 authored-transition contract plus complete worked transitions.

    The engine ships zero looks; this guide gives the API and several
    full-code transitions the agent composes, restyles and mutates. All
    examples are deterministic functions of the phase progress.
    """
    return {
        "version": "9.5",
        "contract": {
            "spec_fields": (
                "transition: {duration: seconds, html: overlay content, css: "
                "overlay styles, js: motion hook, data: free-form params}"
            ),
            "where": (
                "project.transition = default for every boundary; "
                "scene.transition = the boundary INTO that scene (its authored "
                "entrance). Different authored transitions per boundary are the "
                "point. No transition set = hard cut."
            ),
            "boundary_hook": (
                "window.__rkBoundaryCustom = (p, layerA, layerB, ov, ctx) => {...} "
                "- the v9.5 two-scene composite. p: 0..1 boundary progress; "
                "layerA: the OUTGOING scene still rendering live (its last "
                "frames); layerB: the INCOMING scene already rendering (its "
                "first frames); ov: your overlay. The scenes OVERLAP for "
                "duration frames and your code composes them - pushes, wipes, "
                "zoom-throughs, whip pans, doors, glitch slices, 3D rolls, "
                "parallax crosses. Both layers are strict-reset to identity "
                "each frame before your hook; without the hook the engine "
                "falls back to a live crossfade (never a blank plate). "
                "ctx = {p, duration, fps, t, data, from: {id, hue}, "
                "to: {id, hue}, ease(name, t), EASE}. Read "
                "layerA.querySelector('img').src if your look needs frame "
                "copies in the overlay."
            ),
            "hook": (
                "window.__rkTransitionCustom = (pin, pout, sceneEl, overlayEl, ctx) => {...} "
                "- the v8 per-scene overlay model, still fully supported: pin: "
                "entrance progress 0..1; pout: exit progress 0..1; called on every "
                "boundary frame and once more with (1, 0) for cleanup. PREFER "
                "__rkBoundaryCustom: it composes BOTH scenes in one seam (no dip "
                "plates, no empty mid-transition frames); the overlay model styles "
                "one scene at a time."
            ),
            "ctx": (
                "ctx = {pin, pout, entering, scene, duration, data (the transition's "
                "own data object), emotion: {label, hue, energy, valence} at that "
                "moment, sentence, t, ease(name, p), EASE}"
            ),
            "css_progress": (
                "--rk-pin and --rk-pout update every frame on <html>; pure CSS "
                "transitions work without any JS: .bar {transform: "
                "translateX(calc(var(--rk-pin) * 100%))}"
            ),
            "timing": (
                "duration (0.08-2.0s) sets how many frames pin/pout take; the "
                "engine clamps to half the scene on both sides. The agent OWNS "
                "the timing curve via ctx.ease / -rk-pin shaping inside the hook."
            ),
            "safety": (
                "The overlay starts transparent and hidden; write to it freely. "
                "When the boundary ends the engine resets the scene element and "
                "overlay to a strict identity (opacity/transform/filter/clip "
                "cleared), so nothing leaks into the scene."
            ),
        },
        "worked_examples": [
            {
                "kind": "v9.5 boundary composite (two scenes live at once)",
                "examples": [
                    {
                        "name": "push-up (the editorial standard)",
                        "duration": 0.5,
                        "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{const e=ctx.ease('inOutCubic',p);lb.style.transform='translateY('+((1-e)*104)+'%)';la.style.transform='translateY('+(-e*6)+'%) scale('+(1+.03*e)+')';la.style.filter='brightness('+(1-.35*e)+') blur('+(e*1.5)+'px)';};",
                        "why": "B slides up over a parallaxing, dimming A - both scenes alive through the seam.",
                    },
                    {
                        "name": "zoom-through",
                        "duration": 0.44,
                        "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{const e=ctx.ease('inOutCubic',p);la.style.transform='scale('+(1+.45*e)+')';la.style.filter='blur('+(e*13)+'px) brightness('+(1-.22*e)+')';lb.style.opacity=String(Math.min(1,p*1.7));lb.style.transform='scale('+(1.16-.16*e)+')';lb.style.filter='blur('+((1-e)*5)+'px)';};",
                        "why": "A blows up and blurs while B resolves from its own zoom - reads as moving THROUGH the shot.",
                    },
                    {
                        "name": "whip-pan",
                        "duration": 0.36,
                        "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{const e=ctx.ease('inOutQuad',p);const dir=(ctx.data&&ctx.data.dir)||1;const b=Math.sin(Math.min(1,p)*Math.PI)*14;la.style.transform='translateX('+(-e*42*dir)+'%) scale(1.05)';la.style.filter='blur('+b+'px)';lb.style.transform='translateX('+((1-e)*42*dir)+'%) scale(1.05)';lb.style.filter='blur('+b+'px)';};",
                        "why": "Both scenes translate with a motion-blur pulse - the classic fast-cut whip.",
                    },
                    {
                        "name": "diagonal wipe + light bar",
                        "duration": 0.55,
                        "html": "<div class='bar'></div>",
                        "css": ".bar{position:absolute;left:-35%;top:-20%;bottom:-20%;width:18%;background:linear-gradient(100deg,transparent,hsla(var(--rk-hue,45) 96% 70% / .9),transparent);filter:blur(2px)}",
                        "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{const e=ctx.ease('inOutQuad',p);const cut=e*140;lb.style.clipPath='polygon(0% 0%,'+cut+'% 0%,'+cut+'% 115%,0% 115%)';const bar=ov.querySelector('.bar');if(bar){bar.style.transform='translateX('+(p*260-60)+'%) skewX(-12deg)';bar.style.opacity=String(Math.sin(Math.min(1,p)*Math.PI)*.95);}};",
                        "why": "B reveals along a diagonal with a travelling light edge.",
                    },
                    {
                        "name": "iris bloom",
                        "duration": 0.6,
                        "html": "<div class='ring'></div>",
                        "css": ".ring{position:absolute;left:50%;top:46%;width:130px;height:130px;border-radius:50%;transform:translate(-50%,-50%);border:3px solid hsla(var(--rk-hue,45) 96% 74% / .9);box-shadow:0 0 60px hsla(var(--rk-hue,45) 96% 70% / .6)}",
                        "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{const e=ctx.ease('inOutQuad',p);lb.style.clipPath='circle('+(e*95)+'% at 50% 46%)';la.style.filter='brightness('+(1+.5*Math.sin(p*Math.PI))+')';const ring=ov.querySelector('.ring');if(ring){ring.style.transform='translate(-50%,-50%) scale('+(1+e*10)+')';ring.style.opacity=String(Math.max(0,1-p*1.35));}};",
                        "why": "B opens inside a glowing circle; A flares as the iris passes.",
                    },
                    {
                        "name": "3D roll deck",
                        "duration": 0.6,
                        "js": "window.__rkBoundaryCustom=(p,la,lb,ov,ctx)=>{const e=ctx.ease('inOutCubic',p);la.style.transformOrigin='50% 100%';la.style.transform='perspective(1300px) rotateX('+(-e*64)+'deg) translateY('+(-e*26)+'%)';la.style.opacity=String(Math.max(0,1-Math.max(0,(p-.3)*1.5)));lb.style.transformOrigin='50% 100%';lb.style.transform='perspective(1300px) rotateX('+((1-e)*55)+'deg) translateY('+((1-e)*16)+'%)';};",
                        "why": "A rolls away on X while B rolls in from below - depth with one perspective.",
                    },
                ],
            },
            {
                "kind": "v8 per-scene overlay",
                "examples": {
                    "luma_sweep": (
                "// transition: {duration: .6, js: `window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => {\n"
                "//   const e = ctx.ease('inOutQuad', ctx.entering ? pin : pout);\n"
                "//   const lead = e * 260;\n"
                "//   ov.style.opacity = '1';\n"
                "//   ov.style.background =\n"
                "//     'radial-gradient(circle at ' + (ctx.entering ? 110 - lead : -30 + lead) + '% 30%, transparent 46%, #ffb347 78%, #181410 100%)';\n"
                "//   el.style.filter = 'brightness(' + (1 + .5 * (1 - e)) + ')';\n"
                "// }`}"
            ),
            "shape_cascade": (
                "// transition: {duration: .7, js: `(() => {\n"
                "//   let panels = null;\n"
                "//   window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => {\n"
                "//     if (!panels) {\n"
                "//       ov.innerHTML = '';\n"
                "//       panels = [];\n"
                "//       for (let i = 0; i < 14; i++) {\n"
                "//         const d = document.createElement('div');\n"
                "//         d.style.cssText = 'position:absolute;width:14.28%;top:0;bottom:0;background:'\n"
                "//           + ctx.data.colors[i % ctx.data.colors.length] + ';left:' + (i * 100 / 14) + '%;';\n"
                "//         ov.appendChild(d); panels.push(d);\n"
                "//       }\n"
                "//     }\n"
                "//     const q = ctx.entering ? pin : pout;\n"
                "//     panels.forEach((d, i) => {\n"
                "//       const e = ctx.ease('outQuint', Math.max(0, Math.min(1, q * 1.5 - i * .05)));\n"
                "//       d.style.transform = 'translateY(' + (ctx.entering ? (1 - e) * 100 : e * -100) + '%)';\n"
                "//     });\n"
                "//     ov.style.opacity = '1';\n"
                "//   };\n"
                "// })()`, data: {colors: ['#0ea5e9', '#6366f1', '#f472b6']}}"
            ),
            "glitch_slice": (
                "// transition: {duration: .45, js: `(() => {\n"
                "//   window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => {\n"
                "//     const q = ctx.entering ? pin : pout;\n"
                "//     const st = Math.floor(q * 8) / 8;\n"
                "//     const j = Math.sin(st * 91.7) * 26 * (1 - q);\n"
                "//     el.style.transform = 'translateX(' + j + 'px)';\n"
                "//     el.style.filter = 'hue-rotate(' + (40 * (1 - q)) + 'deg) contrast(' + (1 + .6 * (1 - q)) + ')';\n"
                "//     ov.style.opacity = String((1 - q) * .8);\n"
                "//     ov.style.background = 'repeating-linear-gradient(0deg, rgba(0,255,240,.25) 0 2px, transparent 2px 6px, rgba(255,0,120,.2) 6px 9px, transparent 9px 14px)';\n"
                "//   };\n"
                "// })()`}"
            ),
            "card_turn_3d": (
                "// transition: {duration: .65, js: `(() => {\n"
                "//   window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => {\n"
                "//     const q = ctx.entering ? ctx.ease('outCubic', pin) : ctx.ease('inQuad', pout);\n"
                "//     el.style.transformOrigin = 'left center';\n"
                "//     el.style.transform = 'perspective(1200px) rotateY(' + (ctx.entering ? (1 - q) * -88 : q * -88) + 'deg)';\n"
                "//     el.style.filter = 'brightness(' + (1 - .45 * Math.sin(q * Math.PI)) + ')';\n"
                "//     ov.style.opacity = ctx.entering ? String(Math.sin(q * Math.PI) * .35) : String(Math.sin(q * Math.PI) * .35);\n"
                "//     ov.style.background = '#000';\n"
                "//   };\n"
                "// })()`}"
            ),
            "film_burn": (
                "// transition: {duration: .8, js: `(() => {\n"
                "//   window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => {\n"
                "//     const q = ctx.entering ? pin : pout;\n"
                "//     const r = ctx.entering ? (1 - q) * 120 : q * 120;\n"
                "//     ov.style.opacity = '1';\n"
                "//     ov.style.background = 'radial-gradient(circle at 50% 60%, transparent ' + Math.max(0, 70 - r) + '%, '\n"
                "//       + (ctx.data && ctx.data.tint || '#ff7a1a') + ' ' + Math.min(100, 92 - r) + '%, #0c0602 100%)';\n"
                "//     el.style.filter = 'sepia(' + (.65 * (1 - q)) + ') contrast(' + (1 + .5 * (1 - q)) + ')';\n"
                "//   };\n"
                "// })()`, data: {tint: '#ff7a1a'}}"
            ),
            "pure_css_wipe": (
                "// zero-JS transition: the CSS vars do all the motion\n"
                "// transition: {duration: .55, css: `.wipewrap{position:absolute;inset:0;}\n"
                "//   .wipewrap::before{content:'';position:absolute;top:0;bottom:0;left:-12%;width:22%;\n"
                "//     background:linear-gradient(90deg,#f43f5e,#f59e0b);\n"
                "//     transform:translateX(calc((var(--rk-pin) + var(--rk-pout)) * 470%)) rotate(8deg);}`,\n"
                "//   html: `<div class='wipewrap'></div>`}"
            ),
                },
            },
        ],
        "recipes": [
            "Make the transition EMOTIONAL: read ctx.emotion.hue and colour the overlay hsl(ctx.emotion.hue 70% 55%)",
            "Chain two motions: overlay covers (p in), scene reveals under it (p out) - e.g. doors that close on pout and open on pin",
            "Seed variety: derive per-boundary parameters from ctx.data + ctx.scene name, so 100 videos mutate the same authored transition",
            "Reuse ctx.ease instead of reimplementing curves; it accepts linear/quad/cubic/quart/expo/sine/back/elastic/bounce in/out/inOut",
            "A hard cut is a choice too: no transition at all is respected by the engine",
        ],
    }


def motion_guide() -> dict[str, Any]:
    """The v8.1 motion-design contract plus complete worked motion recipes.

    The engine ships motion TOOLS (camera, choreography, kinetic
    typography, particles, parallax, life floor) - zero motion LOOKS. Every
    value below is a parameter the agent sets; the recipes are starting
    points to compose and mutate. Everything is a pure function of time:
    deterministic, byte-identical rerenders, exact 60fps.
    """
    return {
        "version": "8.1",
        "philosophy": (
            "A video that explains only with text is a slide, and a scene that "
            "does not move is a photo. v8.1 makes EVERY video move like a "
            "professional edit: author a compact motion plan per scene (or call "
            "rk.motion from scene js) and the engine choreographs it every frame. "
            "No per-frame JS bookkeeping, no frameworks, no downloaded animation "
            "libraries. And if a scene would otherwise sit frozen, the engine life "
            "floor keeps it alive - the floor never runs when the agent authors "
            "motion, and it can be forced off with life:'off'."
        ),
        "contract": {
            "declarative_plan": (
                "scene.motion = {life, camera, elements, text, particles, parallax} "
                "- the engine registers and applies everything every frame. A whole "
                "cinematic scene can be 10 lines of JSON."
            ),
            "js_api": (
                "rk.motion.cam(spec) | .el(sel, spec) | .stagger(sel, spec) | "
                ".text(sel, opts) | .particles(mount, spec) | .parallax(sel, depth) "
                "| .plan(plan) | .clear() | .noFloor() - register once from scene js "
                "(usually top-level, before the first frame); the motion tick does "
                "the rest. Register-and-forget: never write a rAF loop for these."
            ),
            "life_floor": (
                "life: 'auto' (default) - if the scene has NO motion plan, NO "
                "rk.motion calls and NO animating js, the engine adds a subtle "
                "emotion-aware camera drift + ambient dust so no frame is ever "
                "frozen. Author ANY motion (or set life:'off') and the floor is "
                "gone - the agent owns every pixel. 'subtle' 0.5x / 'normal' 1x / "
                "'rich' 1.7x force it explicitly. Graphic captures (thumbnails/"
                "banners/logos) never take the floor."
            ),
            "camera_wrapper": (
                "The camera transforms #rk-cam, a wrapper the engine creates "
                "around the scene content, so authored transitions keep full "
                "control of #rk-scene. Target elements by your own ids/classes; "
                "avoid '#rk-scene > *' selectors in scene css. Live camera state "
                "is mirrored to css vars --rk-cam-x / --rk-cam-y / --rk-cam-zoom."
            ),
            "overscan": (
                "Dolly/tracking moves expose stage edges when zoom is 1. Keep "
                "zoom >= 1 + (move_px / stage_size), or design content ~5% larger "
                "than the frame for pans. The life floor is overscan-safe already."
            ),
            "sync": (
                "react:{on:'word'|'cue'} pulses an element on every spoken "
                "word/cue with a spring (anticipation dip -> overshoot -> settle) "
                "- figure animation locked to narration with zero timing code. "
                "Combine with rk.sentence / rk.emotion / rk.audio for scene-scale "
                "reactions, and --rk-cam-* vars for css that follows the camera."
            ),
            "determinism": (
                "All motion derives from (t, params, seeds) - seeded rng/noise, "
                "analytic springs, keyframe tracks. Seeking backwards replays "
                "exactly; two renders are byte-identical."
            ),
        },
        "camera_params": {
            "dolly": "[x, y] | {x, y} | track [[t, [x, y]], ...] | {from: [x, y], to: [x, y], dur, ease} - px/frame offset the camera moves",
            "zoom": "number | track | {from, to, dur, ease} - 1 = neutral, >1 pushes in (keep overscan in mind)",
            "rotate": "number | track | {from, to, dur, ease} - degrees",
            "drift": "{amp, speed, zoom} - organic fbm wander (amp px); the cinematic 'alive camera'",
            "shake": "{amp, speed, rot} - handheld micro-shake (amp px)",
            "ease": "default ease name for this camera's tracks (linear/quad/cubic/quart/expo/sine/back/elastic/bounce, in/out/inOut)",
            "seed": "number|string - change for a different drift/noise personality",
        },
        "element_params": {
            "select": "css selector (resolved once found; new DOM is retried for ~4s)",
            "enter.from": "{x, y, scale, rot, skew, opacity, blur} - the pose/opacity/blur the element starts from",
            "enter.dur/.delay/.stagger": "seconds; delay applies to the whole group, stagger to each next element",
            "enter.order": "linear | center | edges | random | reverse - wave direction across the selection",
            "enter.ease|spring": "ease name, or spring:{frequency, damping} for overshoot physics",
            "exit.to/.at/.dur/.ease": "target pose at second 'at' - e.g. title leaves before the next scene",
            "idle.bob/.sway/.wobble/.breathe": "{amp, speed} - continuous seeded life (y/x/rotation/scale)",
            "react.on/.prop/.amp": "on: word|cue; prop: scale|y|rot|opacity; amp scales the spring pulse",
            "origin": "transform-origin for this element",
            "z": "z-index override",
        },
        "text_params": {
            "select": "element whose TEXT gets split (plain text content)",
            "units": "word | char",
            "effect": "rise | slide | flip | blur | scale | mask - starting poses, fully overridable via from",
            "from": "{x, y (em, font-relative), rx, scale, blurFs, opacity, clip, ease} - merge onto the effect",
            "dur/.stagger/.start": "seconds per unit; stagger 0.02-0.08 reads best",
            "idle.wave": "{amp, speed, phase} - continuous per-unit bob after the reveal",
            "note": "units become span.rk-u (inline-block); the original text is kept as aria-label",
        },
        "particles_params": {
            "kind": "dust | embers | snow | confetti | bokeh | sparks (a kind is just a starting param set)",
            "count": "how many (life floor uses 8-130 by emotion energy)",
            "hue": "number | [from, to] | 'emo' (follows the 28-emotion mood hue) | 'rainbow'",
            "size": "[min, max] px",
            "vel": "[[vx0, vx1], [vy0, vy1]] px/s per particle (seeded inside the range)",
            "alpha": "[min, max]",
            "drift": "fbm wind px",
            "shape": "dot | soft | rect | streak",
            "blend": "lighter (glow) | source-over",
            "z": "z-index of the canvas, mount: selector to attach inside (default scene root)",
        },
        "worked_examples": {
            "cinematic_push_in": {
                "scene.motion": (
                    "{life: 'off', camera: {dolly: [0, 24], zoom: {from: 1.14, to: 1.02, dur: 3.2, ease: 'inOutSine'}, "
                    "drift: {amp: 7, speed: 0.05}, rotate: {from: -1.2, to: 0, dur: 3.2}}, "
                    "particles: [{kind: 'dust', count: 46}], text: [{select: 'h1', effect: 'rise', stagger: 0.07}]}"
                ),
                "why": "slow push + drift reads 'cinematic' instantly; kinetic title lands on top",
            },
            "staggered_cards": {
                "scene.motion": (
                    "{elements: [{select: '.card', enter: {from: {y: 90, scale: 0.9, opacity: 0, blur: 6}, "
                    "dur: 0.8, stagger: 0.11, order: 'center', ease: 'outExpo'}, "
                    "idle: {breathe: {amp: 0.015, speed: 0.35}}}]}"
                ),
                "why": "center-out wave + outExpo = the 'premium UI reel' entrance",
            },
            "word_pop_figures": {
                "scene.motion": (
                    "{elements: [{select: '#figure', react: {on: 'word', prop: 'scale', amp: 0.07, frequency: 2.4, damping: 0.4}, "
                    "idle: {bob: {amp: 4, speed: 0.7}}}]}"
                ),
                "why": "every spoken word makes the drawing pulse - sentence-to-visual lock with zero timing math",
            },
            "vertical_gym_energy": {
                "scene.motion": (
                    "{camera: {zoom: {from: 1.05, to: 1.12, dur: 4, ease: 'inOutQuad'}, shake: {amp: 1.6, speed: 2.8}}, "
                    "particles: [{kind: 'embers', count: 40, hue: [18, 40]}], "
                    "text: [{select: '.hook', units: 'char', effect: 'flip', stagger: 0.03, dur: 0.5}]}"
                ),
                "why": "shake+push for training intensity, embers carry the heat, char-flip hook stops the scroll",
            },
            "parallax_world": {
                "scene.motion": (
                    "{camera: {dolly: {from: [-60, 10], to: [60, -10], dur: 5, ease: 'inOutSine'}, zoom: 1.08}, "
                    "parallax: [{select: '.bg-far', depth: 0.25}, {select: '.bg-mid', depth: 0.6}, {select: '.hero', depth: 1.15}], "
                    "particles: [{kind: 'bokeh', count: 14}]}"
                ),
                "why": "depth>1 overshoots the camera = foreground moves FASTER, instant 2.5D depth",
            },
            "js_api_full_control": (
                "// scene js - same power, imperative form:\n"
                "rk.motion.cam({zoom: {from: 1.12, to: 1.0, dur: 2.5, ease: 'outCubic'}});\n"
                "rk.motion.stagger('.stat', {enter: {from: {y: 64, opacity: 0}, dur: 0.7, stagger: 0.09, order: 'random'}});\n"
                "rk.motion.text('#title', {units: 'word', effect: 'blur', stagger: 0.06});\n"
                "rk.motion.particles(null, {kind: 'sparks', count: 60});\n"
                "rk.motion.el('#logo', {enter: {from: {scale: 0, rot: -16}, spring: {frequency: 1.8, damping: 0.5}}});"
            ),
            "exit_before_the_cut": (
                "{elements: [{select: '.title-card', enter: {from: {y: 60, opacity: 0}, dur: 0.7}, "
                "exit: {to: {y: -80, opacity: 0, blur: 4}, at: 3.4, dur: 0.5, ease: 'inQuad'}}]}"
            ),
        },
        "recipes": [
            "Every scene needs a camera opinion: at minimum a 1.03-1.10 push or a dolly track - static cameras are what made renders look cheap",
            "Match camera mood to emotion energy: rk.emotion.energy > 0.6 -> shake + faster push; < 0.35 -> slow drift only",
            "Stagger 0.05-0.12s per element; 'center' for reveals, 'edges' for grids, 'random' with a seed for confetti energy",
            "Kinetic text: word units for hooks, char units for logos/short titles; add idle.wave so revealed text keeps breathing",
            "One particle field per scene maximum, count 20-60; 'dust' for calm, 'embers' for heat, 'sparks' for reveals, 'confetti' for payoffs",
            "Use react.on:'word' on the main visual (figure/logo/graph) - the animation lock to narration is what separates premium from slideshow",
            "Set enter.blur > 0 and clear it in the same move: blur-in sells depth-of-field for free",
            "life:'rich' on calm b-roll scenes gives documentary drift without authoring anything",
            "Force life:'off' when a scene's own js animates everything - the floor never runs on top of authored motion anyway",
        ],
    }
