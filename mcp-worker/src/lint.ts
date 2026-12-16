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

/** The members of the rk namespace the v7 scene runtime defines (clock + RKFX). */
const RK_API = [
  "t", "frame", "fps", "duration", "scene", "data", "project", "images",
  // beat sync + sentence sync + audio reactivity
  "beat", "sentence", "beatSwap", "audio",
  // RKFX math + easing
  "clamp", "lerp", "smoothstep", "map", "easing", "ease", "track", "spring",
  "noise", "noise2", "fbm", "hash", "rng", "hsl", "lerpColor",
  // 3D + bones
  "v3", "mat4", "rig2d", "rig3d", "pose",
];

/** Mirrors renderkit.transitions.TRANSITION_TYPES + auto/custom (schema enum). */
export const TRANSITION_TYPES = [
  "dip", "fade", "slide", "zoom", "wipe",
  "push", "whip", "lift", "roll", "swing", "shake", "tilt", "flip",
  "spin", "dolly", "drop", "rise",
  "wipe-soft", "jam", "doors", "blinds", "venetian", "iris", "diamond",
  "luma", "ripple", "slice",
  "flash", "strobe", "burn", "leak", "glitch", "rgb", "pixel", "grain",
  "morph",
  "cube", "door", "page", "card",
  "auto", "custom",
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

    // v7 per-scene transitions: built-ins or auto only (custom is project-level).
    const sceneTr = scene?.transition;
    if (sceneTr && !TRANSITION_TYPES.includes(String(sceneTr.type))) {
      errors.push(
        `project.scenes.${i}.transition.type: unknown type '${sceneTr.type}' ` +
          `(pick from the 40 built-ins or 'auto')`,
      );
    }
    if (sceneTr && String(sceneTr.type) === "custom") {
      errors.push(
        `project.scenes.${i}.transition: 'custom' is project-level only (one ` +
          `__rkTransitionCustom hook per stage); use a built-in or 'auto' here`,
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

  const projectTr = p.transition;
  if (projectTr && !TRANSITION_TYPES.includes(String(projectTr.type))) {
    errors.push(
      `project.transition.type: unknown type '${projectTr.type}' ` +
        `(pick from the 40 built-ins, 'auto' or 'custom')`,
    );
  }
  const hasSceneTr = (Array.isArray(p.scenes) ? p.scenes : []).some((s: any) => s?.transition);
  if (!projectTr && !hasSceneTr) {
    suggestions.push(
      "add transitions: type 'auto' gives every boundary a different cinematic " +
        "transition; or set per-scene built-ins (whip, glitch, doors, cube, ...)",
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
