"""MCP server: give any AI agent full control of RenderKit over a URL.

Tools let an agent write a whole video (script -> scenes -> image prompts),
render it on GitHub Actions (or locally), watch it, inspect the gallery, and
create temporary InstaBox previews. Run locally over stdio, or as a public
streamable-HTTP endpoint on any host (see README for the Cloudflare Worker).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from .config import LOG, cache_dir, now_iso
from .spec import Captions, Project, load_project


def _build_server(host: str, port: int, path: str, stateless: bool = True):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP(
        "renderkit",
        instructions=(
            "RenderKit v9 turns a project spec into a 60fps video with HTML/CSS/JS scenes, "
            "Kokoro voice, Whisper word captions, unlimited AI SFX, an auto sound design, "
            "a 28-emotion mood layer and AI-composed background music. Every scene is the "
            "agent's own HTML/CSS/JS; there are no templates, no presets, no AI image "
            "generation and NO prebuilt transitions - every boundary look is code you "
            "author. Creative layers built in, use them in every video: "
            "(1) DRAW the subject - rk.vec (SVG construction kit) and rk.human (posable "
            "figure) make any script noun visible: a boy, a room, a gym, a phone. Text-"
            "only scenes are a bug, not a style. renderkit_visual_cookbook ships complete "
            "drawing recipes; "
            "(2) MOTION-DESIGN every scene - scene.motion (camera push/dolly/drift/shake, "
            "staggered element choreography, kinetic typography, particles, parallax) is "
            "executed by the engine each frame with zero per-frame JS, and rk.motion in "
            "scene js gives the same tools imperatively. A scene with no motion anywhere "
            "gets the subtle engine life floor (drift + ambient dust), so nothing ever "
            "sits frozen - author motion to own every pixel, or life:'off' to opt out. "
            "renderkit_motion_guide ships the full param tables + worked plans. Static-"
            "camera text slides are a bug, not a style; "
            "(3) sentence sync - cues never cross a sentence boundary; rk.sentence + the "
            "--rk-sentence/--rk-sp/--rk-shue vars expose the sentence being spoken and "
            "rk.beatSwap('#panels', {from:'random'}) shows one visual PER SENTENCE with "
            "zero timing code; "
            "(4) emotion - the 28-emotion go_emotions model scores every sentence during "
            "prepare; rk.emotion + --rk-emo-hue/--rk-emo-energy/--rk-emo-valence make the "
            "palette and pacing follow the script's feelings; "
            "(5) transitions as code - transition {duration, html, css, js, data} with "
            "window.__rkTransitionCustom(pin, pout, el, overlay, ctx) per boundary frame; "
            "renderkit_transition_guide ships worked examples to mutate; "
            "(6) AI BGM - v9 bgm_tracks composes one track per act of the story, "
            "each from that act's dominant sentence emotion (or "
            "music: {source: 'ai'} for a single whole-video track); "
            "(7) beat sync - rk.beat and the --rk-cue/--rk-beat/--rk-word vars know the "
            "exact cue and word, and motion react:{on:'word'} pulses elements on every "
            "spoken word; (8) audio reactivity - rk.audio.level(t)/bands(t); "
            "(9) RKFX - easing, keyframe tracks, springs, noise, 3D math, bone rigs "

            "injected into every scene. Call renderkit_creative_catalog for the full "
            "surface and renderkit_storytelling_guide (7 archetypes) before writing the "
            "script. Author a Project, validate it, then render."
        ),
        stateless_http=stateless,
        host=host,
        port=port,
        streamable_http_path=path,
        json_response=False,
    )

    @server.tool()
    def renderkit_validate_spec(project: dict) -> str:
        """Validate a RenderKit project spec without rendering. Returns the parsed summary or the exact errors."""
        try:
            p = load_project(project)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
        return json.dumps(
            {
                "ok": True,
                "id": p.id,
                "title": p.title,
                "orientation": p.orientation,
                "width": p.width,
                "height": p.height,
                "fps": p.fps,
                "scenes": [s.id for s in p.scenes],
                "voice": p.voice.voice if p.voice.provider == "kokoro" else "silent",
                "captions": p.captions.enabled,
            },
            ensure_ascii=False,
        )

    @server.tool()
    def renderkit_render_video(
        project: dict,
        render_id: str = "",
        wait: bool = False,
        wait_timeout_seconds: int = 2400,
    ) -> str:
        """Render a full video from a project spec.

        The spec is committed to the render-jobs branch and a GitHub Actions
        workflow renders it in parallel chunks at 60fps, publishes the video to
        the gallery (GitHub Pages) and a release. Set wait=True to block until
        the video is ready and return its gallery URLs.
        """
        try:
            parsed = load_project(project)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
        render_id = (render_id or parsed.id).strip().lower()
        mode = os.environ.get("RENDERKIT_MCP_MODE", "github").lower()
        if mode == "local":
            return _render_local(parsed, Path(cache_dir()) / "outputs" / parsed.id)
        from .github import dispatch_render, wait_for_run

        info = dispatch_render(parsed.model_dump(mode="json"), render_id)
        if not wait or not info.get("run_id"):
            return json.dumps({"ok": True, **info}, ensure_ascii=False)
        run = wait_for_run(info["run_id"], timeout=wait_timeout_seconds)
        conclusion = run.get("conclusion")
        out = {
            "ok": conclusion == "success",
            "run_id": info["run_id"],
            "run_url": run.get("html_url"),
            "conclusion": conclusion,
        }
        if conclusion == "success":
            entry = _find_gallery_entry(parsed.id, attempts=8)
            if entry:
                out["video"] = entry
        return json.dumps(out, ensure_ascii=False)

    @server.tool()
    def renderkit_render_status(run_id: str) -> str:
        """Get a GitHub Actions render run status and its jobs."""
        from .github import get_run, run_jobs

        run = get_run(run_id)
        jobs = run_jobs(run_id)
        return json.dumps(
            {
                "id": run.get("id"),
                "status": run.get("status"),
                "conclusion": run.get("conclusion"),
                "url": run.get("html_url"),
                "jobs": [
                    {"name": j.get("name"), "status": j.get("status"), "conclusion": j.get("conclusion")}
                    for j in jobs
                ],
            },
            ensure_ascii=False,
        )

    @server.tool()
    def renderkit_batch_render(projects: list[dict]) -> str:
        """Dispatch many video projects at once (up to 100). Each gets a unique render id and concurrency group, so new commits never cancel running renders. Returns project paths and run URLs when available."""
        from .github import dispatch_render

        if not projects:
            return json.dumps({"ok": False, "error": "projects must be a non-empty array"})
        items = []
        errors = []
        seen = set()
        for i, raw in enumerate(projects[:100]):
            try:
                p = load_project(raw)
            except Exception as e:  # noqa: BLE001
                errors.append({"index": i, "error": str(e)})
                continue
            rid = p.id
            if rid in seen:
                rid = f"{rid}-{i}"
            seen.add(rid)
            info = dispatch_render(p.model_dump(mode="json"), rid, find=False)
            items.append(info)
        return json.dumps({"ok": not errors, "dispatched": len(items), "items": items, "errors": errors}, ensure_ascii=False)

    @server.tool()
    def renderkit_queue_status(limit: int = 20) -> str:
        """Recent GitHub Actions runs and their status, for batch orchestration."""
        from .github import list_runs

        runs = list_runs(per_page=max(1, min(50, limit)))
        return json.dumps([
            {"id": r.get("id"), "name": r.get("name"), "status": r.get("status"),
             "conclusion": r.get("conclusion"), "created_at": r.get("created_at"), "url": r.get("html_url")}
            for r in runs
        ], ensure_ascii=False)

    @server.tool()
    def renderkit_cancel_render(run_id: int) -> str:
        """Cancel a queued or running render by Actions run id."""
        import requests
        from .github import _token, repo_from_env

        r = requests.post(
            f"https://api.github.com/repos/{repo_from_env()}/actions/runs/{run_id}/cancel",
            headers={"Authorization": f"Bearer {_token()}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"},
            timeout=30,
        )
        return json.dumps({"ok": r.status_code in (202, 200, 409), "status": r.status_code})

    def _uses_beat_sync(scene) -> bool:
        """True when the scene reacts to the script: rk.beat, rk.sentence,
        rk.beatSwap, the __rkBeatHook/__rkSentenceHook callbacks, the
        --rk-cue/--rk-beat/--rk-sentence/--rk-word CSS vars, the data-rk-swap
        auto panels, or the audio-reactive --rk-a-* vars (all of these change
        the visuals as the narration moves on)."""
        import re
        blob = str(scene.js or "") + str(scene.css or "") + str(scene.html or "")
        return bool(re.search(
            r"rk\.beat|rk\.sentence|rk\.beatSwap|rk\.emotion|__rkBeatHook|__rkSentenceHook|"
            r"__rkEmotionHook|data-rk-swap|rk\.motion\.|"
            r"--rk-cue|--rk-beat|--rk-word|--rk-sentence|--rk-emo|--rk-a-",
            blob,
        ))

    def _js_syntax_error(js: str) -> str | None:
        """Parse scene JS with node --check when node is available.

        The engine fails at chunk boot on a SyntaxError, which costs an
        Actions dispatch; failing here keeps 'bad specs fail in a second'.
        Without node the check is skipped rather than guessed."""
        if not js or not str(js).strip():
            return None
        import shutil
        import tempfile
        node = shutil.which("node")
        if not node:
            return None
        try:
            import subprocess
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(str(js))
                path = f.name
            try:
                proc = subprocess.run([node, "--check", path], capture_output=True, text=True, timeout=15)
            finally:
                import os as _os
                _os.unlink(path)
            if proc.returncode != 0:
                lines = [l for l in (proc.stderr or "").strip().splitlines() if l.strip()]
                for cand in lines:
                    if "SyntaxError" in cand or "ReferenceError" in cand:
                        return cand[:160]
                return lines[0][:160] if lines else "node --check failed"
        except Exception:  # noqa: BLE001 - lint must never crash on the check itself
            return None
        return None

    @server.tool()
    def renderkit_lint_project(project: dict) -> str:
        """Catch common agent mistakes before rendering: missing durations, duplicate ids, real-time animation, caption-safe layout, SFX timing and more."""
        from .spec import Project

        errors, suggestions = [], []
        try:
            p = Project.model_validate(project)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "errors": [str(e)]}, ensure_ascii=False)
        ids = [x.id for x in p.scenes]
        if len(ids) != len(set(ids)):
            errors.append("duplicate scene ids")
        for scene in p.scenes:
            if not scene.narration and scene.duration is None:
                errors.append(f"scene {scene.id}: needs narration or duration")
            if scene.images:
                for image in scene.images:
                    if not image.prompt and not image.url:
                        errors.append(f"scene {scene.id}, image {image.name}: needs prompt or url")
                    elif not image.url:
                        suggestions.append(
                            f"scene {scene.id}, image {image.name}: no url means the designed "
                            "procedural fallback, not AI generation (removed in v6); draw it in "
                            "HTML/CSS/JS or give a direct image url"
                        )
            if "transition:" in scene.css:
                suggestions.append(f"scene {scene.id}: CSS transitions run on real time; use CSS animations or rk.t for deterministic motion")
            if "setTimeout" in scene.js and "rk." not in scene.js:
                suggestions.append(f"scene {scene.id}: use the virtual clock (rk.t/rAF) rather than wall-clock timers")
            js_err = _js_syntax_error(scene.js)
            if js_err:
                errors.append(f"scene {scene.id}.js: does not parse ({js_err})")
            if p.captions.enabled and "position:absolute" in scene.css and "bottom:" in scene.css:
                suggestions.append(f"scene {scene.id}: keep the bottom ~12% clear for captions")
            if scene.narration and len(scene.narration.split(".")) < 2 and not _uses_beat_sync(scene):
                suggestions.append(
                    f"scene {scene.id}: narration is one long sentence; split into 2-3 sentence "
                    "beats so visuals can change with each sentence (rk.beatSwap / --rk-sentence)"
                )
            if scene.narration and len(scene.narration) > 240 and not _uses_beat_sync(scene):
                suggestions.append(
                    f"scene {scene.id}: long narration without sentence-reactive visuals will look "
                    "static; use rk.beatSwap('#panels', {from:'random'}) or --rk-sentence to change "
                    "the layout with every sentence"
                )
            if scene.narration and str(scene.html or "").count("<div") >= 2 and not _uses_beat_sync(scene):
                suggestions.append(
                    f"scene {scene.id}: several sibling blocks read perfectly as one-visual-per-"
                    "sentence panels; add data-rk-swap to their container (zero JS)"
                )
        # v8: transitions are authored code - guide, never block
        if not p.transition and not any(s.transition for s in p.scenes):
            suggestions.append(
                "no transitions: every boundary will be a hard cut. Author them as code "
                "(transition {duration, html, css, js}) - per scene, so each boundary can "
                "differ; renderkit_transition_guide() ships worked examples to mutate"
            )
        authored = [s for s in p.scenes if s.transition]
        if p.transition and len(p.transition.js or "") < 20:
            suggestions.append(
                "project.transition has no js hook: the overlay will simply fade in/out. "
                "Define window.__rkTransitionCustom(pin, pout, el, overlay, ctx) for real motion"
            )
        if len(authored) and len(authored) < min(3, len(p.scenes) - 1):
            suggestions.append(
                f"only {len(authored)} scene(s) carry their own transition; give every "
                "boundary a distinct authored look (scene.transition per scene)"
            )
        # v8: text-only scenes are the bug the user sees - nudge toward drawing
        def _visual_richness(scene) -> tuple[int, int]:
            blob = str(scene.html or "") + str(scene.js or "") + str(scene.css or "")
            draw_signals = len(re.findall(
                r"rk\.vec|rk\.human|<svg|<canvas|<img|data-rk-swap|rk\.rig2d|rk\.rig3d", blob))
            text_signals = len(re.findall(
                r"<h1|<h2|<h3|<blockquote|font-size\s*:\s*(?:[5-9]\d|[1-9]\d{2,})(?:\.\d+)?px", blob))
            return draw_signals, text_signals

        for scene in p.scenes:
            draw, texty = _visual_richness(scene)
            if scene.narration and texty >= 1 and draw == 0:
                suggestions.append(
                    f"scene {scene.id}: text-heavy with nothing drawn - a video that only "
                    "shows text loses the viewer. DRAW the subject: rk.vec + rk.human "
                    "(renderkit_visual_cookbook has complete recipes for figures, rooms, "
                    "gyms, streets, objects)"
                )
        # v8.1: motion design - a scene with no authored motion reads as a
        # static slide, the #1 'cheap animation' complaint. The life floor
        # rescues frozen scenes, but a DIRECTED scene always beats the floor.
        from .motion import motion_summary

        msum = motion_summary(p)
        for row in msum["scenes"]:
            sid = row["id"]
            if row["floor"]:
                suggestions.append(
                    f"scene {sid}: no authored motion - the engine life floor will keep it "
                    "alive (slow camera drift + ambient dust). Direct it instead: a "
                    "scene.motion camera push/dolly + staggered entrances + one particle "
                    "field reads premium (renderkit_motion_guide ships worked plans)"
                )
            elif not row["authored"] and not row["floor"] and not row["js_motion"]:
                suggestions.append(
                    f"scene {sid}: life:'off' with no authored motion anywhere = a frozen "
                    "frame. Either author motion or drop life:'off' so the engine floor "
                    "can run"
                )
            elif row["authored"] and not row["camera"] and not row["js_motion"]:
                suggestions.append(
                    f"scene {sid}: motion without a camera reads flat; add a camera opinion "
                    "(zoom push/dolly/drift) to scene.motion.camera"
                )
        if not p.sfx and not (p.sound and p.sound.auto):
            suggestions.append(
                "add AI sfx events, or sound: {auto: true} for the engine's own whoosh/"
                "impact/riser sound design around the narration"
            )
        if not p.captions.css or p.captions.css == Captions().css:
            suggestions.append("customize caption CSS for your visual identity")
        return json.dumps({"ok": not errors, "errors": errors, "suggestions": suggestions}, ensure_ascii=False)

    @server.tool()
    def renderkit_creative_catalog() -> str:
        """The full v8.1 creative surface with copy-paste snippets: drawing kit (rk.vec/rk.human), motion design (scene.motion plans + rk.motion: camera, stagger, kinetic type, particles, parallax, life floor), sentence sync, the 28-emotion layer, transitions as code, AI BGM, beat sync, audio reactivity, RKFX, bone rigs, auto sound design, SFX, captions, graphics. Call this before designing a video."""
        from .creative import creative_catalog

        return json.dumps(creative_catalog(), ensure_ascii=False)

    @server.tool()
    def renderkit_visual_cookbook(topic: str = "") -> str:
        """Code-drawn visual recipes: people (standing/walking/lifting/typing figures, expressive faces), environments (home room, gym, street, nature, space), objects (dumbbell, phone, laptop, bed, house), motion cycles and composition rules. THE fix for text-only videos: call this and DRAW the script's nouns with rk.vec + rk.human."""
        from .creative import visual_cookbook

        return json.dumps(visual_cookbook(topic), ensure_ascii=False)

    @server.tool()
    def renderkit_motion_guide() -> str:
        """The v8.1 motion-design system: scene.motion declarative plans (camera push/dolly/drift/shake, staggered element choreography with waves, kinetic typography, deterministic particles, parallax) + the rk.motion js api + the engine life floor (frozen scenes animate themselves). Full param tables and complete worked plans. THE fix for cheap-looking animation: call this and MOTION-DESIGN every scene, not just one."""
        from .creative import motion_guide

        return json.dumps(motion_guide(), ensure_ascii=False)

    @server.tool()
    def renderkit_transition_guide() -> str:
        """The v8 authored-transition contract (window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx), --rk-pin/--rk-pout, per-scene code, agent-owned timing) plus complete worked transitions - luma sweep, shape cascade, glitch slice, 3D card turn, film burn, pure-CSS wipe - to compose and mutate. There are NO prebuilt transition types in v8."""
        from .creative import transition_guide

        return json.dumps(transition_guide(), ensure_ascii=False)

    @server.tool()
    def renderkit_emotion_analyze(text: str) -> str:
        """Score any text with the 28-emotion go_emotions model (SamLowe/roberta-base ONNX int8, keyless, local CPU): returns all 28 sigmoid scores, the thresholded top-k, the dominant label and its mood (hue/energy/valence/BGM hints). Every render scores the script automatically; use this to probe lines while writing."""
        from . import emotion as emotion_layer

        try:
            scorer = emotion_layer._Scorer.get()
            if scorer is None:
                return json.dumps(
                    {
                        "ok": False,
                        "error": "emotion model unavailable on this machine",
                        "detail": emotion_layer._Scorer.error(),
                        "note": "emotion analysis runs automatically inside every render (the Actions runner downloads the keyless model); standalone scoring needs the model download to succeed here",
                    },
                    ensure_ascii=False,
                )
            scored = scorer.raw_scores([text or " "])
            from emotion.labels import mood as mood_of

            scores = scored[0]
            ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
            dominant = ranked[0][0]
            return json.dumps(
                {
                    "ok": True,
                    "text": text,
                    "dominant": dominant,
                    "top": [{"label": l, "score": s} for l, s in ranked[:5]],
                    "scores": scores,
                    "mood": mood_of(dominant),
                },
                ensure_ascii=False,
            )
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @server.tool()
    def renderkit_storytelling_guide(
        topic: str = "",
        audience: str = "",
        duration_seconds: int = 0,
        archetype: str = "",
    ) -> str:
        """The RenderKit v7 storytelling playbook: one of 7 story archetypes (scroll-stopper, listicle, myth-bust, transformation, tutorial, data-story, mini-doc) with beats, narration recipes, visual/sound direction per beat, scene-length targets and CTA - tuned to topic, audience and duration. Rotate archetypes across a batch so 100 videos under one branding never repeat a structure."""
        from .creative import storytelling_guide

        return json.dumps(
            storytelling_guide(
                topic=topic,
                audience=audience,
                duration_seconds=duration_seconds,
                archetype=archetype,
            ),
            ensure_ascii=False,
        )

    @server.tool()
    def renderkit_project_schema() -> str:
        """JSON Schema for Project and GraphicProject specs."""
        path = Path(__file__).resolve().parent.parent / "docs" / "schema" / "project.schema.json"
        if path.exists():
            return path.read_text(encoding="utf-8")
        from .spec import GraphicProject

        return json.dumps({"project": Project.model_json_schema(), "graphic": GraphicProject.model_json_schema()}, ensure_ascii=False)

    @server.tool()
    def renderkit_example(name: str = "discipline") -> str:
        """Return a complete example project (discipline, code-loop, focus-vertical, ai-agent-day, sfx-demo) or a graphic example."""
        root = Path(__file__).resolve().parent.parent
        candidates = [root / "examples" / f"{name}.json", root / "examples" / "graphics" / f"{name}.json"]
        for path in candidates:
            if path.exists():
                return path.read_text(encoding="utf-8")
        return json.dumps({"ok": False, "error": f"example '{name}' not found"})

    @server.tool()
    def renderkit_list_videos() -> str:
        """List every video in the public gallery (GitHub Pages) with URLs and metadata."""
        return json.dumps(_gallery_index(), ensure_ascii=False)

    @server.tool()
    def renderkit_get_video(video_id: str) -> str:
        """Get one gallery video by id (video URL, poster, captions, InstaBox preview)."""
        entry = _find_gallery_entry(video_id)
        return json.dumps(entry or {"ok": False, "error": f"video '{video_id}' not found"}, ensure_ascii=False)

    @server.tool()
    def renderkit_generate_voice(text: str, voice: str = "af_heart", speed: float = 1.0) -> str:
        """Synthesize narration with local Kokoro TTS (no API key) and return the WAV path."""
        from .voice import synthesize

        out = cache_dir() / "voice" / f"{int(time.time() * 1000)}.wav"
        dur = synthesize(text, out, voice=voice, speed=speed)
        return json.dumps({"path": str(out), "duration": round(dur, 3), "voice": voice}, ensure_ascii=False)

    @server.tool()
    def renderkit_generate_sfx(prompt: str, duration: float = 2.0, sfx_id: str = "", provider: str = "stable-audio") -> str:
        """Generate a sound effect with Stable Audio 3 Small SFX (local model, no API key).

        Each call writes its own uniquely named WAV; effects are cached by
        prompt/duration/steps/seed, so repeats are free.
        """
        from .spec import RenderSettings, SfxEvent
        from .sfx import generate_sfx

        slug = (sfx_id or f"sfx-{int(time.time() * 1000)}").lower()
        slug = "-".join(part for part in re.split(r"[^a-z0-9-]+", slug) if part) or f"sfx-{int(time.time() * 1000)}"
        out = cache_dir() / "sfx" / f"mcp-{int(time.time() * 1000)}"
        settings = RenderSettings()
        event = SfxEvent(name=slug[:64], prompt=prompt, duration=max(0.25, min(11.0, duration)), provider="stable-audio")
        path, dur = generate_sfx(event, settings, out.parent)
        return json.dumps({"path": str(path), "duration": round(dur, 3), "provider": "stable-audio"}, ensure_ascii=False)

    @server.tool()
    def renderkit_transcribe(audio_path: str, model: str = "base.en") -> str:
        """Transcribe an audio file locally with faster-whisper, returning word timestamps."""
        from .captions import transcribe_words

        words = transcribe_words(Path(audio_path), model)
        return json.dumps({"count": len(words), "words": words[:400]}, ensure_ascii=False)

    @server.tool()
    def renderkit_create_graphic(
        project: dict,
        graphic_id: str = "",
        wait: bool = False,
        wait_timeout_seconds: int = 2400,
    ) -> str:
        """Render a social graphic pack (Instagram carousel/single, YouTube thumbnail/banner, logo).

        The spec is committed to render-jobs and a GitHub Actions graphics job renders it.
        Set RENDERKIT_MCP_MODE=local to render on this machine instead.
        """
        try:
            from .spec import GraphicProject, load_graphic

            gp = load_graphic(project)
            graphic_id = (graphic_id or gp.id).strip().lower()
            mode = os.environ.get("RENDERKIT_MCP_MODE", "github").lower()
            if mode == "local":
                from .graphics import render_graphic

                out = Path(cache_dir()) / "graphics" / graphic_id
                meta = render_graphic(gp.model_dump(mode="json"), out)
                return json.dumps({"ok": True, "mode": "local", **meta}, ensure_ascii=False)
            from .github import dispatch_graphic, wait_for_run

            info = dispatch_graphic(gp.model_dump(mode="json"), graphic_id)
            if not wait or not info.get("run_id"):
                return json.dumps({"ok": True, **info}, ensure_ascii=False)
            run = wait_for_run(info["run_id"], timeout=wait_timeout_seconds)
            out = {"ok": run.get("conclusion") == "success", **info, "conclusion": run.get("conclusion"), "run_url": run.get("html_url")}
            if out["ok"]:
                entry = _find_graphic_entry(gp.id)
                if entry:
                    out["graphic"] = entry
            return json.dumps(out, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @server.tool()
    def renderkit_list_graphics() -> str:
        """List every graphic pack in the public gallery."""
        return json.dumps(_graphics_index(), ensure_ascii=False)

    @server.tool()
    def renderkit_get_graphic(graphic_id: str) -> str:
        """Get one graphic pack by id."""
        entry = next((g for g in _graphics_index().get("graphics", []) if g.get("id") == graphic_id), None)
        return json.dumps(entry or {"ok": False, "error": f"graphic '{graphic_id}' not found"}, ensure_ascii=False)

    @server.tool()
    def renderkit_instabox_upload(video_path: str, title: str = "RenderKit video", ttl_hours: float = 6.0) -> str:
        """Upload a rendered video to a temporary InstaBox sandbox and return a public watch URL."""
        from .instabox import InstaBoxClient, create_preview

        try:
            info = create_preview(InstaBoxClient(), Path(video_path), title, ttl_hours=ttl_hours)
            return json.dumps({"ok": True, **info}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @server.tool()
    def renderkit_instabox_cleanup(max_age_hours: float = 6.0, dry_run: bool = False) -> str:
        """Delete old renderkit InstaBox sandboxes to free storage."""
        from .instabox import InstaBoxClient, cleanup_sandboxes

        try:
            deleted = cleanup_sandboxes(InstaBoxClient(), max_age_hours=max_age_hours, dry_run=dry_run)
            return json.dumps({"ok": True, "deleted": deleted}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @server.tool()
    def renderkit_voices() -> str:
        """List available Kokoro voices."""
        from .voice import list_voices

        voices = list_voices()
        return json.dumps({"count": len(voices), "voices": voices}, ensure_ascii=False)

    @server.tool()
    def renderkit_gallery_stats() -> str:
        """Aggregate gallery stats (video count, total duration, orientation split)."""
        from .gallery import stats

        idx = _gallery_index()
        return json.dumps({"stats": stats(idx), "updated_at": idx.get("updated_at")}, ensure_ascii=False)

    @server.resource("gallery://index")
    def gallery_index_resource() -> str:
        """The full gallery index as JSON."""
        return json.dumps(_gallery_index(), ensure_ascii=False)

    return server


def _render_local(project: Project, out_dir: Path) -> str:
    from .render import render_full

    out_dir.mkdir(parents=True, exist_ok=True)
    report = render_full(project.model_dump(mode="json"), out_dir / "bundle", out_dir)
    return json.dumps({"ok": True, "mode": "local", **report}, ensure_ascii=False)


_INDEX_CACHE: dict[str, Any] = {"ts": 0.0, "data": {"videos": []}}
_PAGE_CACHE: dict[int, dict[str, Any]] = {}
_GRAPHICS_CACHE: dict[str, Any] = {"ts": 0.0, "data": {"graphics": []}}


def _gallery_manifest() -> dict[str, Any]:
    import requests

    from .github import repo_from_env

    now = time.time()
    if now - _INDEX_CACHE["ts"] < 20:
        return _INDEX_CACHE["data"]
    url = f"https://raw.githubusercontent.com/{repo_from_env()}/gh-pages/media/index.json"
    try:
        r = requests.get(url, timeout=(10, 30), headers={"Cache-Control": "no-cache"})
        data = r.json() if r.status_code == 200 else {"videos": [], "error": f"HTTP {r.status_code}"}
    except Exception as e:  # noqa: BLE001
        data = {"videos": [], "error": str(e)}
    _INDEX_CACHE["ts"] = now
    _INDEX_CACHE["data"] = data
    return data


def _gallery_page(n: int, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    import requests

    from .github import repo_from_env

    if n in _PAGE_CACHE:
        return _PAGE_CACHE[n]
    manifest = manifest or _gallery_manifest()
    pages = manifest.get("pages") or []
    meta = pages[n - 1] if 1 <= n <= len(pages) else None
    if not meta:
        return {"videos": []}
    url = f"https://raw.githubusercontent.com/{repo_from_env()}/gh-pages/{meta['file']}"
    try:
        data = requests.get(url, timeout=(10, 30), headers={"Cache-Control": "no-cache"}).json()
    except Exception:  # noqa: BLE001
        data = {"videos": []}
    _PAGE_CACHE[n] = data
    return data


def _gallery_index() -> dict[str, Any]:
    manifest = _gallery_manifest()
    if manifest.get("version") == 2 and manifest.get("pages"):
        first = _gallery_page(1, manifest)
        return {
            **manifest,
            "videos": first.get("videos", []),
            "page": 1,
            "note": f"page 1 of {manifest.get('page_count', 1)}; load more pages for older videos",
        }
    return manifest


def _graphics_index() -> dict[str, Any]:
    import requests

    from .github import repo_from_env

    now = time.time()
    if now - _GRAPHICS_CACHE["ts"] < 20:
        return _GRAPHICS_CACHE["data"]
    url = f"https://raw.githubusercontent.com/{repo_from_env()}/gh-pages/media/graphics.json"
    try:
        r = requests.get(url, timeout=(10, 30), headers={"Cache-Control": "no-cache"})
        data = r.json() if r.status_code == 200 else {"graphics": [], "error": f"HTTP {r.status_code}"}
    except Exception as e:  # noqa: BLE001
        data = {"graphics": [], "error": str(e)}
    _GRAPHICS_CACHE["ts"] = now
    _GRAPHICS_CACHE["data"] = data
    return data


def _find_graphic_entry(graphic_id: str, attempts: int = 6) -> dict[str, Any] | None:
    for _ in range(attempts):
        entry = next((g for g in _graphics_index().get("graphics", []) if g.get("id") == graphic_id), None)
        if entry:
            return entry
        time.sleep(5)
        _GRAPHICS_CACHE["ts"] = 0.0
    return None


def _find_gallery_entry(video_id: str, attempts: int = 6) -> dict[str, Any] | None:
    for _ in range(attempts):
        manifest = _gallery_manifest()
        if manifest.get("version") == 2 and manifest.get("pages"):
            for n in range(1, int(manifest.get("page_count") or 0) + 1):
                page = _gallery_page(n, manifest)
                entry = next((v for v in page.get("videos", []) if v.get("id") == video_id), None)
                if entry:
                    return entry
        else:
            entry = next((v for v in manifest.get("videos", []) if v.get("id") == video_id), None)
            if entry:
                return entry
        time.sleep(5)
        _INDEX_CACHE["ts"] = 0.0
        _INDEX_CACHE["data"] = {"videos": []}
        _PAGE_CACHE.clear()
    return None


def serve(
    host: str = "0.0.0.0",
    port: int = 8000,
    path: str = "/mcp",
    token: str = "",
    stdio: bool = False,
) -> None:
    """Run the MCP server over stdio or streamable HTTP (with optional bearer token)."""
    server = _build_server(host=host, port=port, path=path, stateless=not stdio)
    if stdio:
        server.run(transport="stdio")
        return
    import uvicorn

    app = server.streamable_http_app()
    if token:
        from starlette.responses import JSONResponse

        class BearerAuth:
            def __init__(self, app, token: str):
                self.app = app
                self.token = token

            async def __call__(self, scope, receive, send):
                if scope["type"] == "http":
                    headers = dict(scope.get("headers") or [])
                    auth = headers.get(b"authorization", b"").decode("latin-1")
                    if auth != f"Bearer {token}":
                        resp = JSONResponse({"error": "unauthorized"}, status_code=401)
                        await resp(scope, receive, send)
                        return
                await self.app(scope, receive, send)

        app = BearerAuth(app, token)
        LOG.info("MCP HTTP endpoint with bearer token: http://%s:%s%s", host, port, path)
    else:
        LOG.info("MCP HTTP endpoint (no token): http://%s:%s%s", host, port, path)
    uvicorn.run(app, host=host, port=port, log_level="info")
