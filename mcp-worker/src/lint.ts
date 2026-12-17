import { parse as parseJs } from "acorn";
import { Validator } from "@cfworker/json-schema";

export interface LintResult {
  errors: string[];
  suggestions: string[];
}

type Unit = {
  instanceLocation?: string;
  error?: string;
  errors?: Unit[];
};

const FPS_VALUES = [24, 30, 60, 120];

/** The members of the rk namespace the v8 scene runtime defines (clock + RKFX + RKV + emotion). */
const RK_API = [
  "t", "frame", "fps", "duration", "scene", "data", "project", "images",
  // beat sync + sentence sync + audio reactivity + v8 emotion layer
  "beat", "sentence", "beatSwap", "audio", "emotion",
  // v8 vector kit + figure builder
  "vec", "human",
  // RKFX math + easing
  "clamp", "lerp", "smoothstep", "map", "easing", "ease", "track", "spring",
  "noise", "noise2", "fbm", "hash", "rng", "hsl", "lerpColor",
  // 3D + bones
  "v3", "mat4", "rig2d", "rig3d", "pose",
];

/**
 * v8 removed every prebuilt transition type: a transition is code the agent
 * authors (duration + html/css/js + data). Old v5-v7 type names are kept
 * ONLY to fail with a helpful message when an old spec arrives.
 */
export const REMOVED_TRANSITION_TYPES = [
  "dip", "fade", "slide", "zoom", "wipe", "push", "whip", "lift", "roll",
  "swing", "shake", "tilt", "flip", "spin", "dolly", "drop", "rise",
  "wipe-soft", "jam", "doors", "blinds", "venetian", "iris", "diamond",
  "luma", "ripple", "slice", "flash", "strobe", "burn", "leak", "glitch",
  "rgb", "pixel", "grain", "morph", "cube", "door", "page", "card",
  "auto", "custom",
];

/** The authored-transition error the Python engine also produces. */
export const TRANSITION_V8_HINT =
  "v8 removed prebuilt transition types (a preset library is a creative ceiling). " +
  "Author the transition as code: transition {duration, html, css, js, data} - js defines " +
  "window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx); drop the 'type' field. " +
  "See renderkit_transition_guide() for complete worked examples.";

/** The 28 emotion labels (mirrors renderkit.spec.EMOTION_LABELS; test fails if it drifts). */
export const MOOD_LABELS = [
  "admiration", "amusement", "anger", "annoyance", "approval", "caring",
  "confusion", "curiosity", "desire", "disappointment", "disapproval",
  "disgust", "embarrassment", "excitement", "fear", "gratitude", "grief",
  "joy", "love", "nervousness", "optimism", "pride", "realization",
  "relief", "remorse", "sadness", "surprise", "neutral",
];

/** Mirrors renderkit.spec.KOKORO_VOICES; test/lint.test.ts fails if it drifts. */
export const KOKORO_VOICES = [
  "af_alloy", "af_aoede", "af_bella", "af_heart", "af_jessica", "af_kore",
  "af_nicole", "af_nova", "af_river", "af_sarah", "af_sky", "am_adam",
  "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx",
  "am_puck", "am_santa", "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
  "bm_daniel", "bm_fable", "bm_george", "bm_lewis", "ef_dora", "em_alex",
  "em_santa", "ff_siwis", "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
  "if_sara", "im_nicola", "jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro",
  "jm_kumo", "pf_dora", "pm_alex", "pm_santa", "zf_xiaobei", "zf_xiaoni",
  "zf_xiaoxiao", "zf_xiaoyi", "zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang",
];

/** Voice ids advertised by the schema pattern, i.e. the engine's allowlist. */
export function voicesFromSchema(schema: any): string[] {
  const pattern = schema?.$defs?.Voice?.properties?.voice?.pattern;
  if (typeof pattern !== "string") return [];
  const inner = pattern.replace(/^\^/, "").replace(/\$$/, "").replace(/^\(/, "").replace(/\)$/, "");
  return inner.split("|").filter(Boolean);
}

function label(location: string | undefined): string {
  const path = (location || "#").replace(/^#\/?/, "").replace(/\//g, ".");
  return path ? `project.${path}` : "project";
}

/** Flatten the validator's nested output units into one readable line per failure. */
export function flattenErrors(units: Unit[] | undefined, out: string[] = []): string[] {
  for (const unit of units || []) {
    if (unit.errors && unit.errors.length) {
      flattenErrors(unit.errors, out);
      continue;
    }
    if (!unit.error) continue;
    out.push(`${label(unit.instanceLocation)}: ${unit.error}`);
  }
  return out;
}

function validator(schema: unknown): Validator {
  return new Validator(schema as object, "2020-12");
}

/**
 * Validate a project against docs/schema/project.schema.json.
 *
 * The validator reports one failure per keyword, so a project with several bad
 * fields would only surface the first. Every top-level property is therefore
 * validated on its own and scene arrays item by item, which gives the agent the
 * whole list in one pass.
 */
export function lintSchema(schema: any, project: any): string[] {
  const errors: string[] = [];
  const seen = new Set<string>();
  const push = (units: Unit[] | undefined) => {
    for (const line of flattenErrors(units)) {
      if (!seen.has(line)) {
        seen.add(line);
        errors.push(line);
      }
    }
  };

  if (!schema || typeof schema !== "object") return errors;
  const whole = validator(schema).validate(project);
  if (whole.valid) return errors;
  push(whole.errors);

  const properties = (schema.properties || {}) as Record<string, any>;
  for (const [key, value] of Object.entries(project || {})) {
    if (!properties[key]) continue; // unknown keys are reported by the whole-project pass
    const scoped = { ...schema, required: [], properties: { [key]: properties[key] } };
    const result = validator(scoped).validate({ [key]: value });
    if (!result.valid) push(result.errors);
  }

  const sceneSchema = properties.scenes;
  if (sceneSchema && Array.isArray(project?.scenes)) {
    project.scenes.forEach((scene: unknown, index: number) => {
      const scoped = {
        ...schema,
        required: [],
        properties: { scenes: { type: "array", items: sceneSchema.items } },
      };
      const result = validator(scoped).validate({ scenes: [scene] });
      if (result.valid) return;
      for (const line of flattenErrors(result.errors)) {
        // Rewrite the single-item wrapper back to the real index.
        const fixed = line.replace("project.scenes.0", `project.scenes.${index}`);
        if (!seen.has(fixed)) {
          seen.add(fixed);
          errors.push(fixed);
        }
      }
    });
  }
  return errors;
}

/** Cross-field rules that JSON Schema cannot express (uniqueness, fps whitelist, ...). */
export function lintHeuristics(project: any): LintResult {
  const errors: string[] = [];
  const suggestions: string[] = [];
  const p = project || {};

  if (p.width != null && Number(p.width) % 2) errors.push("project.width: must be even (H.264 requirement)");
  if (p.height != null && Number(p.height) % 2) errors.push("project.height: must be even (H.264 requirement)");
  if (p.fps != null && !FPS_VALUES.includes(Number(p.fps))) {
    errors.push(`project.fps: must be one of ${FPS_VALUES.join(", ")}`);
  }

  const ids = new Set<string>();
  (Array.isArray(p.scenes) ? p.scenes : []).forEach((scene: any, i: number) => {
    const id = scene?.id;
    if (id && ids.has(id)) errors.push(`project.scenes.${i}.id: duplicate id '${id}'`);
    if (id) ids.add(id);
    if (!scene?.narration && scene?.duration == null && !scene?.audio) {
      errors.push(`project.scenes.${i}: needs narration, audio or duration`);
    }
    const names = (Array.isArray(scene?.images) ? scene.images : []).map((img: any) => img?.name);
    const dupes = names.filter((n: string, j: number) => n && names.indexOf(n) !== j);
    for (const dupe of new Set(dupes)) errors.push(`project.scenes.${i}.images: duplicate name '${dupe}'`);

    if (scene?.css && String(scene.css).includes("transition:")) {
      suggestions.push(`project.scenes.${i}: CSS transitions run on real time; use CSS animations or rk.t`);
    }
    if (scene?.js && String(scene.js).includes("setTimeout") && !String(scene.js).includes("rk.")) {
      suggestions.push(`project.scenes.${i}: use the virtual clock (rk.t) rather than wall-clock timers`);
    }
    // Scene JS must parse: the engine fails at chunk boot otherwise, which
    // costs an Actions dispatch. acorn is a real parser (no code generation,
    // so it also works inside the Cloudflare Workers V8 sandbox where
    // eval/new Function are disallowed) - bad specs fail here in a second.
    if (scene?.js && typeof scene.js === "string") {
      try {
        parseJs(scene.js, { ecmaVersion: "latest" });
      } catch (e: unknown) {
        if (e instanceof SyntaxError) {
          errors.push(`project.scenes.${i}.js: does not parse (${e.message})`);
        } else {
          throw e;
        }
      }
    }
    const unknown = new Set<string>();
    for (const match of String(scene?.js || "").matchAll(/\brk\.([A-Za-z_$][\w$]*)/g)) {
      if (!RK_API.includes(match[1])) unknown.add(match[1]);
    }
    for (const name of unknown) {
      suggestions.push(
        `project.scenes.${i}: rk.${name} does not exist (v7 adds rk.sentence, rk.beatSwap ` +
          `and the RKFX members); animate from rk.t or the rAF timestamp`,
      );
    }

    // v7 storytelling: the visual layer must follow the script, not lag behind it.
    const narration = String(scene?.narration || "");
    const usesBeat = /rk\.beat|rk\.sentence|rk\.beatSwap|__rkBeatHook|__rkSentenceHook|data-rk-swap|--rk-cue|--rk-beat|--rk-word|--rk-sentence|--rk-a-/.test(
      String(scene?.js || "") + String(scene?.css || "") + String(scene?.html || ""),
    );
    if (narration && narration.length > 240 && !usesBeat) {
      suggestions.push(
        `project.scenes.${i}: long narration without sentence-synced visuals ` +
          `(rk.beatSwap / rk.sentence / --rk-sentence) will look static while the ` +
          `script moves on; change the layout with every sentence`,
      );
    }
    const sentences = narration.split(/[.!?]+/).filter((s: string) => s.trim().length > 0);
    if (sentences.length === 1 && narration.length > 120 && !usesBeat) {
      suggestions.push(
        `project.scenes.${i}: one giant sentence is hard to visualize; split it into 2-3 ` +
          `short sentences so visuals can change with each one`,
      );
    }
    const divCount = (String(scene?.html || "").match(/<div/g) || []).length;
    if (narration && divCount >= 2 && !usesBeat) {
      suggestions.push(
        `project.scenes.${i}: several sibling blocks work perfectly as one-visual-per-` +
          `sentence panels; add data-rk-swap to their container (zero JS)`,
      );
    }

    // v8: transitions are authored code per scene (no types).
    const sceneTr = scene?.transition;
    if (sceneTr && typeof sceneTr === "object") {
      const t: string = String((sceneTr as any).type ?? "");
      if (t && t !== "code") {
        errors.push(`project.scenes.${i}.transition: ${TRANSITION_V8_HINT}`);
      }
      if (!t && !(sceneTr as any).html && !(sceneTr as any).css && !(sceneTr as any).js) {
        errors.push(
          `project.scenes.${i}.transition: needs html, css or js authored from ` +
            `scratch (v8 ships zero prebuilt looks); see renderkit_transition_guide()`,
        );
      }
    }
    // v8: text-only scenes are the bug - nudge toward drawing the subject.
    const blob =
      String(scene?.html || "") + String(scene?.js || "") + String(scene?.css || "");
    const drawSignals = (blob.match(
      /rk\.vec|rk\.human|<svg|<canvas|<img|data-rk-swap|rk\.rig2d|rk\.rig3d/g) || []).length;
    const textSignals = (blob.match(
      /<h1|<h2|<h3|<blockquote|font-size\s*:\s*(?:[5-9]\d|[1-9]\d{2,})(?:\.\d+)?px/g) || []).length;
    if (narration && textSignals >= 1 && drawSignals === 0) {
      suggestions.push(
        `project.scenes.${i}: text-heavy with nothing drawn - DRAW the subject with ` +
          `rk.vec + rk.human (renderkit_visual_cookbook ships complete recipes for ` +
          `figures, rooms, gyms, streets, objects); text-only videos lose viewers`,
      );
    }
  });

  const sfxNames = (Array.isArray(p.sfx) ? p.sfx : []).map((e: any) => e?.name);
  for (const dupe of new Set(sfxNames.filter((n: string, j: number) => n && sfxNames.indexOf(n) !== j))) {
    errors.push(`project.sfx: duplicate name '${dupe}'`);
  }
  const assetNames = (Array.isArray(p.assets) ? p.assets : []).map((a: any) => a?.name);
  for (const dupe of new Set(assetNames.filter((n: string, j: number) => n && assetNames.indexOf(n) !== j))) {
    errors.push(`project.assets: duplicate name '${dupe}'`);
  }

  // v9: multi-BGM storytelling mirrors renderkit.spec's own validators so a
  // broken track list fails here, one second, instead of inside a dispatched
  // Actions render, four minutes later.
  const trackIds = (Array.isArray(p.bgm_tracks) ? p.bgm_tracks : []).map((t: any) => t?.id);
  for (const dupe of new Set(trackIds.filter((n: string, j: number) => n && trackIds.indexOf(n) !== j))) {
    errors.push(`project.bgm_tracks: duplicate id '${dupe}'`);
  }
  if (p.music != null && trackIds.length) {
    errors.push(
      "project: use either music (one whole-video track) or bgm_tracks (multi-act " +
        "storytelling music), not both",
    );
  }
  const sceneIds = new Set((Array.isArray(p.scenes) ? p.scenes : []).map((s: any) => s?.id));
  (Array.isArray(p.bgm_tracks) ? p.bgm_tracks : []).forEach((t: any, i: number) => {
    if (!t || typeof t !== "object") return;
    const unknown = (Array.isArray(t.scenes) ? t.scenes : []).filter((s: any) => !sceneIds.has(s));
    for (const s of unknown) errors.push(`project.bgm_tracks.${i}: references unknown scene id '${s}'`);
    if (t.start != null && t.end != null && Number(t.end) <= Number(t.start)) {
      errors.push(`project.bgm_tracks.${i}: end must be greater than start`);
    }
    if (i === 0 && t.start == null && !((Array.isArray(t.scenes) && t.scenes.length)) && t.end == null) {
      errors.push(
        `project.bgm_tracks.${i}: needs scenes, start or end so the engine can place it on the timeline`,
      );
    }
    if (t.source && String(t.source).toLowerCase() === "ai" && t.mood && !MOOD_LABELS.includes(String(t.mood))) {
      errors.push(
        `project.bgm_tracks.${i}.mood: '${t.mood}' is not one of the 28 emotion labels`,
      );
    }
  });
  if (trackIds.length) {
    suggestions.push(
      "multi-BGM storytelling: each act is composed from its own dominant sentence emotion " +
        "(28-emotion model) or its pinned mood, and neighbours blend with equal-power crossfades",
    );
  }

  const projectTr = p.transition;
  if (projectTr && typeof projectTr === "object") {
    const t: string = String((projectTr as any).type ?? "");
    if (t && t !== "code") {
      errors.push(`project.transition: ${TRANSITION_V8_HINT}`);
    }
    if (!t && String((projectTr as any).js || "").length < 20) {
      suggestions.push(
        "project.transition has no js hook: the overlay will only fade. Define " +
          "window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx) for real motion",
      );
    }
  }
  const hasSceneTr = (Array.isArray(p.scenes) ? p.scenes : []).some((s: any) => s?.transition);
  if (!projectTr && !hasSceneTr) {
    suggestions.push(
      "no transitions: every boundary will be a hard cut. Author them as code - " +
        "per scene, so each boundary can differ; renderkit_transition_guide() ships " +
        "worked examples to mutate",
    );
  }
  if (!p.sfx || !p.sfx.length) {
    if (p.sound?.auto) {
      suggestions.push("auto sound design is on: whooshes at scene boundaries, an opening impact and a closing riser");
    } else {
      suggestions.push("add AI sfx events or sound: {auto: true} for the engine's own sound design; there is no event-count limit");
    }
  }
  return { errors, suggestions };
}

export function lintProject(schema: any, project: any): LintResult & { validated: boolean } {
  const heuristics = lintHeuristics(project);
  const schemaErrors = schema ? lintSchema(schema, project) : [];
  const errors = [...schemaErrors];
  for (const error of heuristics.errors) {
    if (!errors.includes(error)) errors.push(error);
  }
  return { errors, suggestions: heuristics.suggestions, validated: Boolean(schema) };
}
