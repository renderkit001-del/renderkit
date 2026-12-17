import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { KOKORO_VOICES, MOOD_LABELS, REMOVED_TRANSITION_TYPES, TRANSITION_V8_HINT, lintHeuristics, lintProject, lintSchema, voicesFromSchema } from "../src/lint.ts";

const bundle = JSON.parse(readFileSync(new URL("../../docs/schema/project.schema.json", import.meta.url), "utf8"));
const schema = bundle.project;

function base(patch: Record<string, unknown> = {}) {
  return { id: "demo", title: "Demo", scenes: [{ id: "one", narration: "hello" }], ...patch };
}

test("accepts a minimal valid project", () => {
  const result = lintProject(schema, base());
  assert.deepEqual(result.errors, []);
  assert.equal(result.validated, true);
});

test("rejects crf above the engine limit", () => {
  const errors = lintSchema(schema, base({ render: { crf: 31 } }));
  assert.ok(errors.some((e) => e.includes("greater than 30")), JSON.stringify(errors));
});

test("rejects an unknown voice", () => {
  const errors = lintSchema(schema, base({ voice: { voice: "xx_nope" } }));
  assert.ok(errors.some((e) => e.includes("project.voice.voice")), JSON.stringify(errors));
});

test("accepts a real kokoro voice", () => {
  assert.deepEqual(lintSchema(schema, base({ voice: { voice: "bf_emma" } })), []);
});

test("accepts a very large sfx stack (no event-count cap)", () => {
  // v5 removed the 40-event cap: sound design is limited only by generation
  // time, and every event is cached by prompt/duration/steps/seed.
  const sfx = Array.from({ length: 200 }, (_, i) => ({ name: `hit-${i}`, prompt: "impact" }));
  assert.deepEqual(lintSchema(schema, base({ sfx })), []);
});

test("still rejects invalid sfx events inside a large stack", () => {
  const sfx = [
    { name: "hit", prompt: "impact", duration: 12 },
    { name: "hit-2", prompt: "impact" },
  ];
  const errors = lintSchema(schema, base({ sfx }));
  assert.ok(errors.some((e) => e.includes("greater than 11")), JSON.stringify(errors));
});

test("rejects unknown properties", () => {
  const errors = lintSchema(schema, base({ nope: true }));
  assert.ok(errors.some((e) => e.includes("project.nope")), JSON.stringify(errors));
});

test("reports every bad field in one pass", () => {
  const errors = lintSchema(schema, base({ render: { crf: 31 }, voice: { speed: 2 } }));
  assert.ok(errors.some((e) => e.includes("greater than 30")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("greater than 1.6")), JSON.stringify(errors));
});

test("v8: accepts an authored (typeless) transition", () => {
  const transition = {
    duration: 0.5,
    html: '<div class="shutter"></div>',
    css: ".shutter{position:absolute;inset:0;background:#111;transform:translateX(calc((1 - var(--rk-pin)) * -100%))}",
  };
  assert.deepEqual(lintSchema(schema, base({ transition })), []);
});

test("v8: per-scene authored transitions pass; the v7 'type' field fails with the guide hint", () => {
  const authored = {
    id: "tr2", title: "tr",
    scenes: [{
      id: "a", narration: "hello",
      transition: {
        duration: 0.6,
        js: "window.__rkTransitionCustom = (pin, pout, el, ov, ctx) => { ov.style.opacity = String(1 - pin); };",
      },
    }],
  };
  assert.deepEqual(lintHeuristics(authored as any).errors, [], "per-scene authored code is the v8 way");

  const old = {
    id: "tr3", title: "tr",
    scenes: [{ id: "a", narration: "hello", transition: { type: "whip", dir: "auto" } }],
  };
  assert.ok(
    lintHeuristics(old as any).errors.some((e) => e.includes("v8 removed prebuilt transition types")),
    "the v7 built-in must fail loudly with the guidance",
  );

  const bogus = {
    id: "tr4", title: "tr",
    scenes: [{ id: "a", narration: "hello", transition: { type: "teleport" } }],
  };
  assert.ok(
    lintHeuristics(bogus as any).errors.some((e) => e.includes("v8 removed prebuilt transition types")),
    "unknown scene transition type must fail fast",
  );
});

test("v8: a transition with no code at all is an error, not a silent no-op", () => {
  const bad = { id: "tr5", title: "tr", scenes: [{ id: "a", narration: "hello", transition: { duration: 0.5 } }] };
  const { errors } = lintHeuristics(bad as any);
  assert.ok(errors.some((e) => e.includes("html, css or js")), JSON.stringify(errors));
});

test("v8: every removed v7 type fails with the same hint", () => {
  for (const type of REMOVED_TRANSITION_TYPES) {
    const errors = lintHeuristics(base({ transition: { type, duration: 0.5 } }) as any).errors;
    assert.ok(errors.some((e) => e.includes("v8 removed prebuilt transition types")), type);
  }
});

test("v8: no transitions anywhere suggests authored code (never blocks)", () => {
  const { errors, suggestions } = lintHeuristics(base() as any);
  assert.deepEqual(errors, []);
  assert.ok(suggestions.some((s) => s.includes("hard cut")), "should mention the hard cut default");
  assert.ok(suggestions.some((s) => s.includes("renderkit_transition_guide")), "should point at the guide");
});

test("v8: text-only scenes get the draw-it suggestion; drawn scenes do not", () => {
  const texty = {
    id: "tx1", title: "tx",
    scenes: [{ id: "a", narration: "hello world", html: "<h1>BIG TEXT</h1>" }],
  };
  assert.ok(
    lintHeuristics(texty as any).suggestions.some((s) => s.includes("DRAW the subject")),
    "a text-only scene must be nudged toward rk.vec/rk.human",
  );

  const drawn = {
    id: "tx2", title: "tx",
    scenes: [{ id: "a", narration: "hello world", html: "<h1>BIG TEXT</h1>", js: "rk.human.draw(rk.vec.svg('#s'), rig.joints({}, rk.t), {skin:'#f8e7d8'});" }],
  };
  assert.ok(
    !lintHeuristics(drawn as any).suggestions.some((s) => s.includes("DRAW the subject")),
    "a drawn scene must not be nagged",
  );
});

test("v8: rk.vec, rk.human and rk.emotion are real members", () => {
  const project = {
    id: "rkv", title: "rkv",
    scenes: [{
      id: "a", duration: 2,
      js: "const s = rk.vec.svg('#x'); rk.human.draw(s, j, {}); const hue = rk.emotion.hue;",
    }],
  };
  const { suggestions } = lintHeuristics(project as any);
  assert.ok(!suggestions.some((s) => s.includes("does not exist")), "vec/human/emotion must be known");
});

test("flags odd dimensions and unsupported fps", () => {
  const { errors } = lintProject(schema, base({ width: 1601, height: 901, fps: 50 }));
  assert.ok(errors.some((e) => e.includes("width: must be even")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("height: must be even")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("fps")), JSON.stringify(errors));
});

test("flags duplicate scene ids and silent scenes", () => {
  const project = base({
    scenes: [
      { id: "one", narration: "hello" },
      { id: "one", narration: "again" },
      { id: "two" },
    ],
  });
  const { errors } = lintProject(schema, project);
  assert.ok(errors.some((e) => e.includes("duplicate id 'one'")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("needs narration, audio or duration")), JSON.stringify(errors));
});

test("flags duplicate sfx names", () => {
  const sfx = [
    { name: "boom", prompt: "impact" },
    { name: "boom", prompt: "impact" },
  ];
  const { errors } = lintProject(schema, base({ sfx }));
  assert.ok(errors.some((e) => e.includes("duplicate name 'boom'")), JSON.stringify(errors));
});

test("still lints when the schema cannot be fetched", () => {
  const { errors, validated } = lintProject(null, base({ fps: 50 }));
  assert.equal(validated, false);
  assert.ok(errors.some((e) => e.includes("fps")), JSON.stringify(errors));
});

test("bundled voice list matches the schema allowlist", () => {
  const fromSchema = voicesFromSchema(schema);
  assert.ok(fromSchema.length > 0, "schema exposes no voice pattern");
  assert.deepEqual([...KOKORO_VOICES].sort(), [...fromSchema].sort());
});

test("every bundled voice is accepted, invented ones are not", () => {
  for (const voice of KOKORO_VOICES) {
    assert.deepEqual(lintSchema(schema, base({ voice: { voice } })), [], voice);
  }
  for (const bogus of ["am_george", "am_cho", "af_nope"]) {
    assert.ok(lintSchema(schema, base({ voice: { voice: bogus } })).length > 0, bogus);
  }
});

test("unknown rk members are suggested away", () => {
  const project = {
    id: "rk-api",
    title: "rk api",
    scenes: [{ id: "a", duration: 2, js: "rk.onFrame((t) => { el.style.opacity = rk.t; });" }],
  };
  const { errors, suggestions } = lintHeuristics(project as any);
  assert.equal(errors.length, 0, "a bad rk member must not block a render");
  assert.ok(
    suggestions.some((s) => s.includes("rk.onFrame does not exist")),
    "expected a suggestion naming rk.onFrame",
  );
  assert.ok(!suggestions.some((s) => s.includes("rk.t does not exist")), "rk.t is real");
});

test("a scene that only uses rk.t raises no rk suggestion", () => {
  const project = { id: "ok", title: "ok", scenes: [{ id: "a", duration: 2, js: "el.style.opacity = rk.t / 2;" }] };
  const { suggestions } = lintHeuristics(project as any);
  assert.ok(!suggestions.some((s) => s.includes("does not exist")));
});

test("a render id renames the spec so the gallery slot matches the release", async () => {
  const { withRenderId } = await import("../src/ids.ts");
  const project = { id: "thirty-seconds", scenes: [] };
  assert.equal(withRenderId(project, "thirty-seconds-v2").id, "thirty-seconds-v2");
  assert.equal(project.id, "thirty-seconds", "the caller's object must not change");
  assert.equal(withRenderId(project, "THIRTY-SECONDS"), project, "an equal id is left alone");
  assert.equal(withRenderId(project, undefined), project);
});

test("scene js that does not parse is an error, not a wasted dispatch", () => {
  const project = {
    id: "js-parse",
    title: "js parse",
    scenes: [{ id: "a", duration: 2, js: "(() => { console.log(1) " }],
  };
  const { errors } = lintHeuristics(project as any);
  assert.ok(errors.some((e) => e.includes("does not parse")), JSON.stringify(errors));
});

test("valid scene js passes the parse check", () => {
  const project = {
    id: "js-parse-ok",
    title: "js parse ok",
    scenes: [
      {
        id: "a",
        duration: 2,
        js: "(() => { const el = document.querySelector('.x'); window.__rkBeatHook = (ci, b) => { el.textContent = b.text; }; })();",
      },
    ],
  };
  const { errors } = lintHeuristics(project as any);
  assert.deepEqual(errors, []);
});

test("a beat-hook-only scene is not flagged as static", () => {
  const long = "This is a long static narration without any beat usage and it keeps going well past the threshold so the heuristic fires for sure, yes.";
  const lazy = { id: "b1", title: "b", scenes: [{ id: "a", narration: long, js: "el.textContent = 'x';" }] };
  const hooked = { id: "b2", title: "b", scenes: [{ id: "a", narration: long, js: "window.__rkBeatHook = (ci, b) => {};" }] };
  const lazyNag = lintHeuristics(lazy as any).suggestions.some((s) => s.includes("beat") || s.includes("sentence"));
  const hookedNag = lintHeuristics(hooked as any).suggestions.some((s) => s.includes("static") || s.includes("hard to visualize"));
  assert.ok(lazyNag, "a flat scene must be nudged toward sentence/beat sync");
  assert.ok(!hookedNag, "a __rkBeatHook scene must not be nagged");
});

test("v7: a beatSwap scene is not flagged as static", () => {
  const long = "This is a long static narration without any beat usage and it keeps going well past the threshold so the heuristic fires for sure, yes.";
  const swapped = {
    id: "s1", title: "s",
    scenes: [{ id: "a", narration: long, html: '<div data-rk-swap="random"><div>1</div><div>2</div></div>' }],
  };
  const nag = lintHeuristics(swapped as any).suggestions.some((s) => s.includes("static"));
  assert.ok(!nag, "data-rk-swap panels change per sentence; no static nag");
});



test("v7: auto sound design replaces the no-sfx nag with an info line", () => {
  const quiet = { id: "q1", title: "q", scenes: [{ id: "a", narration: "hello" }] };
  assert.ok(
    lintHeuristics(quiet as any).suggestions.some((s) => s.includes("sound: {auto: true}")),
    "silent projects are pointed at the auto sound design",
  );
  const autoSound = { ...quiet, sound: { auto: true } };
  assert.deepEqual(lintHeuristics(autoSound as any).errors, []);
});

// ---------------------------------------------------------------- v9 multi-BGM

test("v9: accepts a healthy bgm_tracks list (scene windows + pinned moods)", () => {
  const project = base({
    scenes: [
      { id: "one", narration: "hello" },
      { id: "two", narration: "there" },
      { id: "three", narration: "friend" },
    ],
    bgm_tracks: [
      { id: "calm", source: "ai", scenes: ["one"], mood: "caring" },
      { id: "storm", source: "ai", scenes: ["two"], mood: "fear", crossfade: 2 },
      { id: "win", source: "ai", scenes: ["three"], mood: "pride" },
    ],
  });
  const result = lintProject(schema, project as any);
  assert.deepEqual(result.errors, [], JSON.stringify(result.errors));
});

test("v9: music and bgm_tracks are mutually exclusive", () => {
  const errors = lintHeuristics(base({
    music: { source: "ai" },
    bgm_tracks: [{ id: "a", source: "ai", end: 5 }],
  }) as any).errors;
  assert.ok(errors.some((e) => e.includes("not both")), JSON.stringify(errors));
});

test("v9: duplicate track ids, unknown scenes and flipped windows fail before dispatch", () => {
  const dupes = lintHeuristics(base({
    bgm_tracks: [
      { id: "a", source: "ai", end: 5 },
      { id: "a", source: "ai", start: 5, end: 9 },
    ],
  }) as any).errors;
  assert.ok(dupes.some((e) => e.includes("duplicate id 'a'")), JSON.stringify(dupes));

  const ghost = lintHeuristics(base({
    bgm_tracks: [{ id: "a", source: "ai", scenes: ["nope"] }],
  }) as any).errors;
  assert.ok(ghost.some((e) => e.includes("unknown scene id 'nope'")), JSON.stringify(ghost));

  const flipped = lintHeuristics(base({
    bgm_tracks: [{ id: "a", source: "ai", start: 9, end: 2 }],
  }) as any).errors;
  assert.ok(flipped.some((e) => e.includes("greater than start")), JSON.stringify(flipped));
});

test("v9: a track with no placement at all fails; a first track with only an end is fine", () => {
  const lost = lintHeuristics(base({
    bgm_tracks: [{ id: "lost", source: "ai" }],
  }) as any).errors;
  assert.ok(lost.some((e) => e.includes("needs scenes, start or end")), JSON.stringify(lost));

  const chained = lintHeuristics(base({
    bgm_tracks: [{ id: "a", source: "ai", end: 5 }, { id: "b", source: "ai" }],
  }) as any).errors;
  assert.deepEqual(chained, [], JSON.stringify(chained));
});

test("v9: a pinned mood that is not one of the 28 labels fails (no silent neutral music)", () => {
  const errors = lintHeuristics(base({
    bgm_tracks: [{ id: "a", source: "ai", end: 5, mood: "exited" }],
  }) as any).errors;
  assert.ok(errors.some((e) => e.includes("not one of the 28 emotion labels")), JSON.stringify(errors));
});

test("v9: the mood label list stays in lockstep with the engine's 28", () => {
  // mirrors engine/tests/test_v9_creative.py::test_emotion_labels_match_the_emotion_package
  assert.equal(MOOD_LABELS.length, 28);
  assert.ok(MOOD_LABELS.includes("neutral"));
  assert.ok(MOOD_LABELS.includes("nervousness"));
});
