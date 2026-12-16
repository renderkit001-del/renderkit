"""The v6 creative catalog and storytelling playbook.

Two MCP-facing knowledge tools that give an agent the full creative surface
(with copy-paste code snippets) and a concrete story structure before it
writes a single scene. Pure data - no engine imports - so the MCP worker and
the local server can both serve it cheaply.
"""
from __future__ import annotations

from typing import Any


def creative_catalog() -> dict[str, Any]:
    """Every creative layer available in a v6 scene, with working snippets."""
    return {
        "version": "6",
        "principle": (
            "Every frame is the agent's own HTML/CSS/JS rendered by a deterministic "
            "virtual clock at exact 60fps. No templates, no presets, no AI image "
            "generation. All motion must be a function of rk.t / rk.frame."
        ),
        "beat_sync": {
            "what": (
                "The engine knows exactly which caption cue (sentence) and word is "
                "being spoken at every frame. Visuals can change with every sentence, "
                "so the picture always matches the script."
            ),
            "js": (
                "if (rk.beat.index !== lastBeat) { lastBeat = rk.beat.index; "
                "panel.dataset.beat = rk.beat.index; } // rk.beat: index, count, text, "
                "word, wordIndex, progress, wordProgress; hook: window.__rkBeatHook = "
                "(i, beat) => {...} fires once per new cue"
            ),
            "css_vars": (
                "--rk-cue (cue index, -1 between), --rk-beat (0..1 progress through the "
                "current sentence), --rk-word (active word index), --rk-wordp (0..1 "
                "through the word). Example: .panel{opacity:calc(.25 + .75 * var(--rk-beat))}"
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
            "primitives": "dip, fade, slide, zoom, wipe with custom duration and colour",
            "custom": (
                "type 'custom' with html/css/js: the engine publishes --rk-pin/--rk-pout "
                "progress and calls window.__rkTransitionCustom(pin, pout, sceneEl, "
                "overlayEl) every frame. Author any look from scratch (shutters, wipes, "
                "glitch shatters, irises)."
            ),
        },
        "sound": {
            "voice": "Kokoro TTS, 54 voices, local, no API key",
            "sfx": (
                "Unlimited AI SFX events (Stable Audio 3 Small, local model): "
                "sfx: [{name, prompt, start, duration, volume}] - stack and overlap freely; "
                "cached by prompt/duration/steps/seed"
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
            "Change the visual on every beat: one panel/idea per sentence, animated via --rk-beat",
            "Pair each scene with 1-3 SFX hits at its beat boundaries; whoosh on transitions",
            "Bass-reactive glows make narration feel alive even on static layouts",
            "For 3D without WebGL, use rk.rig3d + rk.mat4.project and draw with absolutely positioned divs",
        ],
    }


def storytelling_guide(topic: str = "", audience: str = "", duration_seconds: int = 0) -> dict[str, Any]:
    """A concrete story spine for a RenderKit video, tuned to topic/audience/duration."""
    topic = (topic or "").strip()
    audience = (audience or "").strip()
    dur = int(duration_seconds or 0)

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

    return {
        "topic": topic or "(unset)",
        "audience": audience or "general",
        "duration_seconds": dur,
        "scene_budget": {
            "scenes": scenes_target,
            "seconds_per_scene": scene_seconds,
            "rule": "2-3 short sentences per scene; one visual idea per sentence (beat)",
        },
        "structure": [
            {
                "beat": "hook",
                "share": 0.12,
                "goal": "Stop the scroll in the first 1.5 seconds with the strongest claim, question or visual",
                "narration": f"One bold sentence about {topic or 'the topic'} - no greeting, no 'in this video'",
                "visual": "Full-screen kinetic type or a bass-reactive hero graphic; text enters with rk.ease('outBack')",
                "sound": "Deep impact SFX at 0.0s; riser under the last 0.5s",
            },
            {
                "beat": "problem / tension",
                "share": 0.18,
                "goal": "Name the pain or the misconception; make it specific and visual",
                "narration": "2 sentences: what people get wrong, what it costs them",
                "visual": "Split layout: wrong way vs reality; flip panels on --rk-cue",
                "sound": "Low pulse or ticking SFX synced to --rk-a-bass",
            },
            {
                "beat": "insight / turn",
                "share": 0.2,
                "goal": "The one idea that reframes everything - this is the heart of the video",
                "narration": "1-2 sentences, slow and clear; this is the line people quote",
                "visual": "Big center-stage statement, word-by-word karaoke emphasis with --rk-wordp",
                "sound": "Music drops out; single airy SFX as the line lands",
            },
            {
                "beat": "steps / proof",
                "share": 0.3,
                "goal": "Concrete steps, numbers, or one mini-story that proves the insight",
                "narration": "1 short sentence per step, 2-4 steps; each step is its own beat",
                "visual": "Numbered cards or a 2D bone-rig diagram building up; every sentence swaps the card",
                "sound": "Soft tick SFX on each step boundary (__rkBeatHook)",
            },
            {
                "beat": "payoff / CTA",
                "share": 0.2,
                "goal": "Close the loop: repeat the hook line, then one clear action",
                "narration": "Callback to the hook + a single specific CTA",
                "visual": "Return to the hook visual but resolved; end card with rk.spring motion",
                "sound": "Whoosh on the transition, final impact under the CTA",
            },
        ],
        "narration_style": [
            "Short sentences. Concrete nouns. Active voice.",
            "Speak in beats of 5-12 words; every sentence earns the next one",
            "No preamble ('today we will...'), no filler ('basically', 'actually')",
            "Contrast words: but, so, yet - they carry the story",
            "Read it aloud once; cut every word that does not move the story",
        ],
        "visual_beat_sync": [
            "Layout changes on --rk-cue; motion inside a beat uses --rk-beat progress",
            "Enter elements with rk.ease('outCubic'/'outBack'), exit with 'inQuad'",
            "One idea per beat: if a beat needs 2 paragraphs of text, split the scene",
            "Audio-reactive layers (glows, scales, particles) fill the gaps between layout changes",
        ],
        "transitions_and_sound": [
            "Custom HTML/CSS/JS transitions between scenes (type 'custom'); whoosh SFX across each",
            "1-3 SFX per scene at beat boundaries; keep narration dominant (sfx volume 0.5-0.8)",
            "Music optional: music.source with volume 0.10-0.15 and fade_out 2s",
        ],
        "composition": [
            "Keep the bottom 12% clear for captions",
            f"{'Vertical 1080x1920: big type (7-11% of width), center-weighted' if audience and 'short' in audience.lower() else '1920x1080: strong left/right rule-of-thirds anchors'}",
            "Contrast beats: full-screen statement, then dense layout, then whitespace",
        ],
        "workflow": [
            "renderkit_storytelling_guide -> write the script beats",
            "renderkit_creative_catalog -> pick the visual/sound layers",
            "renderkit_lint_project -> renderkit_render_video -> renderkit_get_video",
        ],
    }
